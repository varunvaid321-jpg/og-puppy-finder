#!/usr/bin/env python3
"""
OG Puppy Finder - The Original Puppy Discovery Tool
Find adorable puppies from trusted sources across the web
"""

import requests
from bs4 import BeautifulSoup
import json
import time
import random
import re
import hashlib
from datetime import datetime
import sqlite3
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, 'data', 'puppy_listings.db')

class OGPuppyFinder:
    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8',
            'Accept-Language': 'en-CA,en-US;q=0.9,en;q=0.8',
            'Accept-Encoding': 'gzip, deflate, br',
            'Connection': 'keep-alive',
            'Upgrade-Insecure-Requests': '1',
        })
        self.setup_database()
        
    def setup_database(self):
        """Set up our puppy database"""
        os.makedirs(os.path.join(BASE_DIR, 'data'), exist_ok=True)
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS puppy_listings (
                id TEXT PRIMARY KEY,
                title TEXT,
                breed TEXT,
                price TEXT,
                location TEXT,
                description TEXT,
                contact_info TEXT,
                source_site TEXT,
                image_url TEXT,
                found_at TIMESTAMP,
                is_active BOOLEAN DEFAULT 1
            )
        ''')
        # Add columns if upgrading from old schema
        for col in ['image_url TEXT', 'ad_posted_date TEXT', 'puppy_dob TEXT']:
            try:
                cursor.execute(f'ALTER TABLE puppy_listings ADD COLUMN {col}')
            except sqlite3.OperationalError:
                pass  # Column already exists

        conn.commit()
        conn.close()
        print("🐕 Puppy database ready!")
    
    COMMON_BREEDS = [
        'Golden Retriever', 'Labrador', 'French Bulldog', 'German Shepherd',
        'Siberian Husky', 'Husky', 'Poodle', 'Goldendoodle', 'Labradoodle',
        'Bernedoodle', 'Cockapoo', 'Shih Tzu', 'Maltese', 'Pomeranian',
        'Chihuahua', 'Beagle', 'Rottweiler', 'Boxer', 'Dachshund',
        'Great Dane', 'Doberman', 'Australian Shepherd', 'Aussie',
        'Border Collie', 'Cavalier', 'Corgi', 'Bulldog', 'Pitbull',
        'Pit Bull', 'Cane Corso', 'Mastiff', 'Bernese', 'Newfoundland',
        'Samoyed', 'Akita', 'Shiba', 'Yorkie', 'Yorkshire',
        'Bichon', 'Havanese', 'Cocker Spaniel', 'Springer Spaniel',
        'Weimaraner', 'Vizsla', 'Pointer', 'Setter', 'Retriever',
        'Shepherd', 'Terrier', 'Schnauzer', 'Papillon', 'Pug',
        'King Charles', 'Great Pyrenees', 'Mini Aussie',
    ]

    ONTARIO_CITIES = [
        'Toronto', 'Ottawa', 'Mississauga', 'Brampton', 'Hamilton',
        'London', 'Markham', 'Vaughan', 'Kitchener', 'Windsor',
        'Richmond Hill', 'Oakville', 'Burlington', 'Oshawa', 'Barrie',
        'St. Catharines', 'Cambridge', 'Kingston', 'Guelph', 'Thunder Bay',
        'Waterloo', 'Chatham', 'Brantford', 'Sudbury', 'Peterborough',
        'Niagara', 'Sarnia', 'Belleville', 'Cornwall', 'North Bay',
        'Whitby', 'Ajax', 'Pickering', 'Newmarket', 'Orangeville',
        'Woodstock', 'Stratford', 'Orillia', 'Brockville', 'Simcoe',
        'Scarborough', 'Etobicoke', 'North York', 'GTA',
    ]

    def _guess_breed(self, text):
        text_lower = text.lower()
        for b in self.COMMON_BREEDS:
            if b.lower() in text_lower:
                return b
        return "Mixed/Unknown"

    def _find_location(self, text):
        text_lower = text.lower()
        for city in self.ONTARIO_CITIES:
            if city.lower() in text_lower:
                return f"{city}, ON"
        return "Ontario"

    def _find_card_container(self, element, max_depth=8):
        """Walk up the DOM to find the full card/listing container."""
        node = element
        for _ in range(max_depth):
            parent = node.parent
            if parent is None or parent.name in ('body', 'html', '[document]'):
                break
            parent_html = str(parent)
            # Keep walking up if parent contains price or image signals
            if 'media.kijiji.ca' in parent_html or '$' in parent.get_text():
                node = parent
            else:
                # Try one more level even without signals — cards are often deeper
                node = parent
                break
        return node

    def _extract_price_from_html(self, html_text, plain_text):
        """Extract price using multiple strategies."""
        # Strategy 1: dollar sign followed by digits (handles "$ 1,200" with space)
        match = re.search(r'\$\s*\d[\d,]*(?:\.\d{2})?', plain_text)
        if match:
            return match.group(0).replace(' ', '')
        # Strategy 2: look for price-related attributes in raw HTML
        match = re.search(r'(?:price|amount)["\s:=]*\$?\s*(\d[\d,]*(?:\.\d{2})?)', html_text, re.IGNORECASE)
        if match:
            return f"${match.group(1)}"
        if 'free' in plain_text.lower():
            return "Free"
        return "Please Contact"

    def _extract_posting_date(self, text):
        """Extract when the ad was posted from listing page text."""
        # "Posted X days ago" / "Posted X hours ago"
        m = re.search(r'(?:posted|listed)\s+(\d+)\s+(day|hour|minute|week|month)s?\s+ago', text, re.IGNORECASE)
        if m:
            return f"{m.group(1)} {m.group(2)}s ago"
        # "Posted on Jan 15, 2026" style
        m = re.search(r'(?:posted|listed)\s+(?:on\s+)?(\w+\s+\d{1,2}(?:,?\s*\d{4})?)', text, re.IGNORECASE)
        if m:
            return m.group(1)
        # Kijiji date-time element pattern
        m = re.search(r'datetime="(\d{4}-\d{2}-\d{2})', text)
        if m:
            return m.group(1)
        return ""

    def _extract_puppy_dob(self, text):
        """Extract puppy date of birth or age from listing text."""
        text_lower = text.lower()
        # "born on Jan 5" / "born January 5, 2026"
        m = re.search(r'born\s+(?:on\s+)?(\w+\s+\d{1,2}(?:[,\s]+\d{4})?)', text, re.IGNORECASE)
        if m:
            return f"Born {m.group(1)}"
        # "DOB: Jan 5, 2026" / "DOB Jan 5"
        m = re.search(r'(?:DOB|D\.O\.B\.?|date\s+of\s+birth)[:\s]+(\w+[\s\d,]+\d)', text, re.IGNORECASE)
        if m:
            return m.group(1).strip()
        # "X weeks old"
        m = re.search(r'(\d+)\s*weeks?\s*old', text_lower)
        if m:
            return f"{m.group(1)} weeks old"
        # "X months old"
        m = re.search(r'(\d+)\s*months?\s*old', text_lower)
        if m:
            return f"{m.group(1)} months old"
        return ""

    def _fetch_listing_detail(self, url):
        """Fetch an individual listing page for richer data."""
        delay = random.uniform(1, 3)
        time.sleep(delay)
        try:
            resp = self.session.get(url, timeout=15)
            resp.raise_for_status()
            return resp.text
        except requests.RequestException:
            return None

    def scrape_kijiji_ontario(self):
        """Gently scrape Kijiji Ontario dog/puppy listings - single page only"""
        url = 'https://www.kijiji.ca/b-dogs-puppies/ontario/c126l9004'

        # Random delay to look human (3-7 seconds)
        delay = random.uniform(3, 7)
        print(f"   Waiting {delay:.1f}s before fetching...")
        time.sleep(delay)

        try:
            response = self.session.get(url, timeout=15)
            response.raise_for_status()
        except requests.RequestException as e:
            print(f"   Request failed: {e}")
            return None

        soup = BeautifulSoup(response.content, 'html.parser')
        puppies = []

        # Find all listing links
        listing_links = soup.find_all('a', href=True)
        seen_titles = set()

        for link in listing_links:
            href = link.get('href', '')
            if '/v-dogs-puppies/' not in href and '/v-chiens-chiots/' not in href:
                continue

            # Extract title
            title_el = link.find(['h3', 'h2', 'h4'])
            if not title_el:
                title_text = link.get_text(strip=True)
                if len(title_text) < 10 or len(title_text) > 200:
                    continue
            else:
                title_text = title_el.get_text(strip=True)

            if not title_text or title_text in seen_titles:
                continue
            seen_titles.add(title_text)

            # Walk up to find the full card container for price/image/location
            card = self._find_card_container(link)
            card_html = str(card)
            card_text = card.get_text(' ', strip=True)

            # Extract price from card (improved)
            price = self._extract_price_from_html(card_html, card_text)

            # Extract first image URL from card
            image_url = ''
            img_match = re.search(r'https://media\.kijiji\.ca/api/v1/[^"\'>\s]+', card_html)
            if img_match:
                image_url = img_match.group(0)

            # Location and breed
            location = self._find_location(card_text)
            breed = self._guess_breed(title_text)

            listing_url = f"https://www.kijiji.ca{href}" if href.startswith('/') else href

            puppies.append({
                'title': title_text,
                'breed': breed,
                'price': price,
                'location': location,
                'description': title_text,
                'contact_info': listing_url,
                'source_site': 'kijiji',
                'image_url': image_url,
                'ad_posted_date': '',
                'puppy_dob': '',
            })

        if not puppies:
            print("   Could not parse any listings from the page.")
            return None

        # Fetch detail pages for richer data (price, DOB, posting date)
        print(f"   Fetching detail pages for {len(puppies)} listings...")
        for i, puppy in enumerate(puppies):
            url = puppy['contact_info']
            if not url.startswith('http'):
                continue
            detail_html = self._fetch_listing_detail(url)
            if not detail_html:
                continue
            detail_soup = BeautifulSoup(detail_html, 'html.parser')
            detail_text = detail_soup.get_text(' ', strip=True)

            # Try to get a better price from the detail page
            if puppy['price'] == 'Please Contact':
                puppy['price'] = self._extract_price_from_html(detail_html, detail_text)

            # Extract posting date and DOB
            puppy['ad_posted_date'] = self._extract_posting_date(detail_html)
            puppy['puppy_dob'] = self._extract_puppy_dob(detail_text)

            # Get fuller description from detail page
            desc_tag = detail_soup.find('div', {'itemprop': 'description'})
            if not desc_tag:
                desc_tag = detail_soup.find('div', class_=re.compile(r'description', re.I))
            if desc_tag:
                puppy['description'] = desc_tag.get_text(' ', strip=True)[:500]

            if (i + 1) % 10 == 0:
                print(f"   ... processed {i + 1}/{len(puppies)} detail pages")

        return puppies

    def find_sample_puppies(self):
        """Find some sample puppies to show the system works"""
        print("🔍 OG Puppy Finder is searching for adorable puppies...")
        time.sleep(2)  # Simulate search time
        
        # Sample puppy listings (like what we'd find on real sites)
        sample_puppies = [
            {
                "title": "Adorable Golden Retriever Puppies Ready for Loving Homes!",
                "breed": "Golden Retriever",
                "price": "$1,200",
                "location": "Toronto, ON",
                "description": "Beautiful, healthy Golden Retriever puppies looking for their forever families! Parents are both gentle, family dogs. Puppies are well-socialized with children.",
                "contact_info": "Email: goldenlove@email.com",
                "source_site": "pet_marketplace"
            },
            {
                "title": "Sweet Labrador Puppies - Yellow & Chocolate Available",
                "breed": "Labrador Retriever", 
                "price": "$950",
                "location": "Vancouver, BC",
                "description": "Labs are perfect family companions! These little ones are playful, smart, and ready to bring joy to your home. Health checked and first shots done.",
                "contact_info": "Phone: (604) 555-0123",
                "source_site": "puppy_directory"
            },
            {
                "title": "French Bulldog Babies - Rare Blue Eyes",
                "breed": "French Bulldog",
                "price": "$3,200",
                "location": "Calgary, AB", 
                "description": "Exceptional French Bulldog puppies with stunning blue eyes. From champion bloodlines, these little characters will steal your heart!",
                "contact_info": "Website: frenchielovers.ca",
                "source_site": "breeder_network"
            },
            {
                "title": "German Shepherd Pups - Loyal & Intelligent",
                "breed": "German Shepherd",
                "price": "$1,600",
                "location": "Ottawa, ON",
                "description": "German Shepherd puppies from working dog parents. These intelligent, loyal companions will be perfect for active families.",
                "contact_info": "Text: (613) 555-0456",
                "source_site": "pet_marketplace"
            },
            {
                "title": "Husky Puppies with Beautiful Blue Eyes",
                "breed": "Siberian Husky",
                "price": "$1,400", 
                "location": "Edmonton, AB",
                "description": "Striking Husky puppies ready for adventure! These energetic, beautiful dogs need active families who love the outdoors.",
                "contact_info": "Email: huskyheaven@email.com",
                "source_site": "puppy_directory"
            }
        ]
        
        return sample_puppies
    
    def save_puppy_listing(self, puppy):
        """Save a puppy listing to our database"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        unique_id = hashlib.md5(f"{puppy['title']}-{puppy['location']}".encode()).hexdigest()[:12]

        cursor.execute('''
            INSERT OR REPLACE INTO puppy_listings
            (id, title, breed, price, location, description, contact_info, source_site, image_url, found_at, ad_posted_date, puppy_dob)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            unique_id,
            puppy['title'],
            puppy['breed'],
            puppy['price'],
            puppy['location'],
            puppy['description'],
            puppy['contact_info'],
            puppy['source_site'],
            puppy.get('image_url', ''),
            datetime.now(),
            puppy.get('ad_posted_date', ''),
            puppy.get('puppy_dob', ''),
        ))

        conn.commit()
        conn.close()
    
    def search_for_puppies(self):
        """Main puppy search function"""
        print("🐾 Welcome to OG Puppy Finder!")
        print("🔍 Searching for the perfect puppies...")
        print("-" * 50)
        
        # Try real Kijiji scrape first, fall back to sample data
        print("🌐 Trying Kijiji Ontario...")
        puppies = self.scrape_kijiji_ontario()
        if puppies:
            print(f"   Got {len(puppies)} real listings from Kijiji!")
        else:
            print("   Kijiji scrape didn't work, using sample data instead.")
            puppies = self.find_sample_puppies()
        
        # Save to database
        saved_count = 0
        for puppy in puppies:
            self.save_puppy_listing(puppy)
            saved_count += 1
            print(f"🐕 Found: {puppy['breed']} - {puppy['price']} ({puppy['location']})")
            time.sleep(0.5)  # Small delay for nice output
        
        print("-" * 50)
        print(f"✅ Search complete! Found {len(puppies)} adorable puppies")
        print(f"💾 Saved {saved_count} listings to database")
        print("🌐 Run the web viewer to see all details!")
        
        return {
            'total_found': len(puppies),
            'saved': saved_count,
            'timestamp': datetime.now()
        }
    
    def show_recent_finds(self):
        """Show recent puppy finds"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        cursor.execute('''
            SELECT title, breed, price, location, source_site
            FROM puppy_listings 
            ORDER BY found_at DESC 
            LIMIT 5
        ''')
        
        recent = cursor.fetchall()
        
        if recent:
            print("\n🏆 Recent Puppy Discoveries:")
            print("=" * 40)
            for title, breed, price, location, source in recent:
                print(f"🐕 {breed} - {price}")
                print(f"   📍 {location}")
                print(f"   📝 {title[:50]}...")
                print()
        
        conn.close()

def main():
    """Run the OG Puppy Finder"""
    finder = OGPuppyFinder()
    
    print("🐾 Starting OG Puppy Finder...")
    
    # Search for puppies
    results = finder.search_for_puppies()
    
    # Show what we found
    finder.show_recent_finds()
    
    print(f"\n🎉 Happy puppy hunting!")
    print(f"💡 Tip: Run 'python3 puppy_dashboard.py' to see results in your web browser!")

if __name__ == "__main__":
    main()