#!/usr/bin/env python3
"""
OG Puppy Finder Dashboard
Beautiful web interface to view your puppy discoveries
"""

from flask import Flask, render_template, jsonify
import sqlite3
from datetime import datetime, timedelta
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, 'data', 'puppy_listings.db')

app = Flask(__name__)

def get_puppy_data():
    """Get puppy data from database"""
    if not os.path.exists(DB_PATH):
        return []

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    cursor.execute('''
        SELECT * FROM puppy_listings
        WHERE is_active = 1
        ORDER BY found_at DESC
    ''')

    puppies = [dict(row) for row in cursor.fetchall()]
    conn.close()

    return puppies

@app.route('/')
def dashboard():
    """Main dashboard page"""
    puppies = get_puppy_data()

    # Calculate stats
    total_puppies = len(puppies)
    breeds = list(set([p['breed'] for p in puppies if p['breed']]))
    locations = list(set([p['location'] for p in puppies if p['location']]))

    # Price analysis
    prices = []
    for puppy in puppies:
        if puppy['price']:
            price_str = puppy['price'].replace('$', '').replace(',', '')
            try:
                price = int(price_str)
                prices.append(price)
            except:
                pass

    avg_price = sum(prices) // len(prices) if prices else 0

    stats = {
        'total': total_puppies,
        'breeds': len(breeds),
        'locations': len(locations),
        'avg_price': avg_price
    }

    return render_template('puppy_dashboard.html', puppies=puppies, stats=stats)

@app.route('/api/puppies')
def api_puppies():
    """API endpoint for puppy data"""
    return jsonify(get_puppy_data())

if __name__ == '__main__':
    # Check if we have data
    if not os.path.exists(DB_PATH):
        print("❌ No puppy data found!")
        print("💡 Run 'python3 og_puppy_finder.py' first to find some puppies!")
        exit(1)

    print("🚀 Starting OG Puppy Finder Dashboard...")
    print("🌐 Open your browser and go to: http://localhost:5001")
    print("🐕 Press Ctrl+C to stop the dashboard")

    debug = os.environ.get('FLASK_DEBUG', 'false').lower() == 'true'
    port = int(os.environ.get('PORT', 5001))
    app.run(debug=debug, host='0.0.0.0', port=port)
