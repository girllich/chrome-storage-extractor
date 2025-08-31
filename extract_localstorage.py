#!/usr/bin/env python3
"""
Chrome localStorage Extractor

This script reads Chrome's localStorage LevelDB files and allows you to:
1. List all websites that have localStorage data
2. Extract data from a specific website
"""

import plyvel
import json
import sys
import os
import argparse
import sqlite3
import subprocess
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

def get_chrome_user_data_path():
    """Get the Chrome User Data path from environment variable."""
    path = os.getenv("CHROME_USER_DATA_PATH")
    if not path:
        print("❌ CHROME_USER_DATA_PATH environment variable not set!")
        print("   Please copy .env.example to .env and set your Chrome User Data path.")
        sys.exit(1)
    return path

def list_origins(db_path):
    """List all origins (websites) that have localStorage data."""
    try:
        db = plyvel.DB(db_path)
        origins = set()
        
        for key, value in db:
            try:
                key_str = key.decode('utf-8', errors='ignore')
                if key_str.startswith('_'):
                    parts = key_str.split('\x00')
                    if len(parts) >= 2:
                        origin = parts[0][1:]  # Remove the leading '_'
                        if origin:
                            origins.add(origin)
            except:
                continue
        
        db.close()
        return sorted(list(origins))
    
    except Exception as e:
        print(f"❌ Error reading database: {e}")
        return []

def extract_origin_data(db_path, target_origin):
    """Extract localStorage data for a specific origin."""
    try:
        db = plyvel.DB(db_path)
        origin_data = {}
        
        for key, value in db:
            try:
                key_str = key.decode('utf-8', errors='ignore')
                if key_str.startswith('_'):
                    parts = key_str.split('\x00')
                    if len(parts) >= 2:
                        origin = parts[0][1:]
                        if origin == target_origin:
                            storage_key = parts[1][1:] if len(parts[1]) > 0 else parts[1]
                            # Try different decodings
                            try:
                                # First try UTF-8
                                value_str = value.decode('utf-8', errors='ignore')
                            except:
                                try:
                                    # Then try UTF-16LE
                                    value_str = value.decode('utf-16le', errors='ignore').rstrip('\x00')
                                except:
                                    # Finally try latin-1 as fallback
                                    value_str = value.decode('latin-1', errors='ignore')
                            
                            # Clean up null bytes and control characters
                            value_str = value_str.replace('\x00', '').strip()
                            if value_str:  # Only add non-empty values
                                origin_data[storage_key] = value_str
            except:
                continue
        
        db.close()
        return origin_data
    
    except Exception as e:
        print(f"❌ Error extracting data: {e}")
        return {}

def get_available_profiles():
    """Get list of available Chrome profiles with localStorage data."""
    base_path = get_chrome_user_data_path()
    profiles = []
    
    # Check for profiles that exist and have localStorage data
    for item in os.listdir(base_path):
        if item in ["Default", "Profile 2", "Profile 3", "Profile 4", "Guest Profile"]:
            profile_path = os.path.join(base_path, item, "Local Storage", "leveldb")
            if os.path.exists(profile_path) and os.listdir(profile_path):
                profiles.append(item)
    
    return sorted(profiles)

def search_website_across_profiles(search_term):
    """Search for websites containing the search term across all profiles."""
    base_chrome_path = get_chrome_user_data_path()
    available_profiles = get_available_profiles()
    results = {}
    
    for profile in available_profiles:
        chrome_db_path = f"{base_chrome_path}{profile}/Local Storage/leveldb/"
        origins = list_origins(chrome_db_path)
        
        # Filter origins that contain the search term (case-insensitive)
        matching_origins = [origin for origin in origins if search_term.lower() in origin.lower()]
        
        if matching_origins:
            results[profile] = matching_origins
    
    return results

def list_cookies_origins(profile_path):
    """List all origins (websites) that have cookies."""
    cookies_db_path = os.path.join(profile_path, "Network", "Cookies")
    
    if not os.path.exists(cookies_db_path):
        return []
    
    try:
        conn = sqlite3.connect(f"file:{cookies_db_path}?mode=ro", uri=True)
        cursor = conn.cursor()
        
        cursor.execute("SELECT DISTINCT host_key FROM cookies ORDER BY host_key")
        origins = [row[0] for row in cursor.fetchall()]
        
        conn.close()
        return origins
    except Exception as e:
        print(f"❌ Error reading cookies database: {e}")
        return []

def extract_cookies_data(profile_path, target_host):
    """Extract cookie data for a specific host."""
    cookies_db_path = os.path.join(profile_path, "Network", "Cookies")
    
    if not os.path.exists(cookies_db_path):
        return {}
    
    try:
        conn = sqlite3.connect(f"file:{cookies_db_path}?mode=ro", uri=True)
        cursor = conn.cursor()
        
        cursor.execute("""
            SELECT name, value, host_key, path, expires_utc, is_secure, is_httponly, creation_utc, last_access_utc
            FROM cookies 
            WHERE host_key = ? OR host_key = ?
            ORDER BY name
        """, (target_host, f".{target_host}"))
        
        cookies_data = {}
        for row in cursor.fetchall():
            name, value, host_key, path, expires_utc, is_secure, is_httponly, creation_utc, last_access_utc = row
            cookies_data[name] = {
                "value": value,
                "host": host_key,
                "path": path,
                "expires": expires_utc,
                "secure": bool(is_secure),
                "httponly": bool(is_httponly),
                "created": creation_utc,
                "last_accessed": last_access_utc
            }
        
        conn.close()
        return cookies_data
    except Exception as e:
        print(f"❌ Error extracting cookies: {e}")
        return {}

def search_cookies_across_profiles(search_term):
    """Search for cookie hosts containing the search term across all profiles."""
    base_chrome_path = get_chrome_user_data_path()
    available_profiles = get_available_profiles()
    results = {}
    
    for profile in available_profiles:
        profile_path = f"{base_chrome_path}{profile}/"
        origins = list_cookies_origins(profile_path)
        
        # Filter origins that contain the search term (case-insensitive)
        matching_origins = [origin for origin in origins if search_term.lower() in origin.lower()]
        
        if matching_origins:
            results[profile] = matching_origins
    
    return results

def list_indexeddb_origins(profile_path):
    """List all origins that have IndexedDB data."""
    indexeddb_path = os.path.join(profile_path, "IndexedDB")
    
    if not os.path.exists(indexeddb_path):
        return []
    
    try:
        origins = []
        for item in os.listdir(indexeddb_path):
            if item.endswith("_0.indexeddb.leveldb"):
                # Decode the origin name from the directory name
                origin = item.replace("_0.indexeddb.leveldb", "")
                # Convert encoded characters back
                origin = origin.replace("_", ":")
                if origin.startswith("https_"):
                    origin = origin.replace("https_", "https://", 1)
                elif origin.startswith("http_"):
                    origin = origin.replace("http_", "http://", 1)
                origins.append(origin)
        
        return sorted(origins)
    except Exception as e:
        print(f"❌ Error reading IndexedDB directory: {e}")
        return []

def extract_indexeddb_data(profile_path, target_origin, full_output=False):
    """Extract IndexedDB data for a specific origin using dfindexeddb CLI."""
    indexeddb_path = os.path.join(profile_path, "IndexedDB")
    
    if not os.path.exists(indexeddb_path):
        return {}
    
    try:
        # Encode the origin to match directory name format
        encoded_origin = target_origin.replace("://", "_", 1).replace(":", "_")
        db_dir = f"{encoded_origin}_0.indexeddb.leveldb"
        db_path = os.path.join(indexeddb_path, db_dir)
        
        if not os.path.exists(db_path):
            return {}
        
        # Use dfindexeddb CLI to parse the IndexedDB
        cmd = [
            "dfindexeddb", "db",
            "-s", db_path,
            "--format", "chrome",
            "-o", "json"
        ]
        
        result = subprocess.run(cmd, capture_output=True, text=True)
        
        if result.stdout:
            # Just return the raw dfindexeddb output
            if not full_output:
                lines = result.stdout.strip().split('\n')
                if len(lines) > 100:  # Show first 100 lines by default
                    truncated_output = '\n'.join(lines[:100])
                    return {"dfindexeddb_output": f"{truncated_output}\n\n... (Truncated - showing first 100 of {len(lines)} lines. Use --full to see all records.)"}
            
            return {"dfindexeddb_output": result.stdout}
        else:
            return {"dfindexeddb_output": "No output from dfindexeddb"}
        
        return {}
        
    except subprocess.CalledProcessError as e:
        print(f"❌ Error running dfindexeddb: {e}")
        if e.stderr:
            print(f"   Error output: {e.stderr}")
        return {}
    except Exception as e:
        print(f"❌ Error extracting IndexedDB data: {e}")
        return {}

def search_indexeddb_across_profiles(search_term):
    """Search for IndexedDB origins containing the search term across all profiles."""
    base_chrome_path = get_chrome_user_data_path()
    available_profiles = get_available_profiles()
    results = {}
    
    for profile in available_profiles:
        profile_path = f"{base_chrome_path}{profile}/"
        origins = list_indexeddb_origins(profile_path)
        
        # Filter origins that contain the search term (case-insensitive)
        matching_origins = [origin for origin in origins if search_term.lower() in origin.lower()]
        
        if matching_origins:
            results[profile] = matching_origins
    
    return results

def main():
    parser = argparse.ArgumentParser(description='Extract Chrome localStorage data')
    parser.add_argument('--list', '-l', action='store_true', 
                       help='List all websites with localStorage data')
    parser.add_argument('--extract', '-e', type=str, 
                       help='Extract data from specific website')
    parser.add_argument('--profile', '-p', type=str, default='Default',
                       help='Chrome profile to use')
    parser.add_argument('--list-profiles', action='store_true',
                       help='List available Chrome profiles')
    parser.add_argument('--full', '-f', action='store_true',
                       help='Show full values without truncation')
    parser.add_argument('--key', '-k', type=str,
                       help='Extract only a specific key from the website')
    parser.add_argument('--search', '-s', type=str,
                       help='Search for websites containing the given term across all profiles')
    parser.add_argument('--storage-type', '-t', type=str, default='all',
                       choices=['all', 'localStorage', 'cookies', 'indexeddb'],
                       help='Specify storage type to search/list (default: all)')
    parser.add_argument('--list-cookies', action='store_true',
                       help='List all websites with cookies')
    parser.add_argument('--list-indexeddb', action='store_true',
                       help='List all websites with IndexedDB data')
    parser.add_argument('--extract-cookies', type=str,
                       help='Extract cookies from specific website')
    parser.add_argument('--extract-indexeddb', type=str,
                       help='Extract IndexedDB data from specific website')
    parser.add_argument('--search-and-dump', type=str,
                       help='Search and dump ALL data from matching websites across all profiles')
    
    args = parser.parse_args()
    
    base_chrome_path = get_chrome_user_data_path()
    
    if args.list_profiles:
        print("🔍 Available Chrome profiles with localStorage data:")
        available_profiles = get_available_profiles()
        for i, profile in enumerate(available_profiles, 1):
            print(f"  {i}. {profile}")
        return
    
    if args.search:
        print(f"🔍 Searching for websites containing '{args.search}' across all profiles...")
        all_results = {}
        
        if args.storage_type in ['all', 'localStorage']:
            localStorage_results = search_website_across_profiles(args.search)
            for profile, origins in localStorage_results.items():
                if profile not in all_results:
                    all_results[profile] = {}
                all_results[profile]['localStorage'] = origins
        
        if args.storage_type in ['all', 'cookies']:
            cookies_results = search_cookies_across_profiles(args.search)
            for profile, origins in cookies_results.items():
                if profile not in all_results:
                    all_results[profile] = {}
                all_results[profile]['cookies'] = origins
        
        if args.storage_type in ['all', 'indexeddb']:
            indexeddb_results = search_indexeddb_across_profiles(args.search)
            for profile, origins in indexeddb_results.items():
                if profile not in all_results:
                    all_results[profile] = {}
                all_results[profile]['indexeddb'] = origins
        
        if all_results:
            total_matches = sum(
                len(origins) for profile_data in all_results.values() 
                for origins in profile_data.values()
            )
            print(f"\n📋 Found {total_matches} matching websites across {len(all_results)} profiles:\n")
            
            for profile, storage_data in all_results.items():
                print(f"📂 {profile}:")
                for storage_type, origins in storage_data.items():
                    if origins:
                        icon = {"localStorage": "🗄️", "cookies": "🍪", "indexeddb": "💾"}.get(storage_type, "📦")
                        print(f"  {icon} {storage_type}:")
                        for i, origin in enumerate(origins, 1):
                            print(f"    {i:2d}. {origin}")
                print()
        else:
            print(f"❌ No websites found containing '{args.search}'")
        return
    
    if args.search_and_dump:
        print(f"🔍💾 Searching and dumping ALL data for websites containing '{args.search_and_dump}' across all profiles...")
        print("=" * 100)
        
        # Get search results for all storage types
        localStorage_results = search_website_across_profiles(args.search_and_dump)
        cookies_results = search_cookies_across_profiles(args.search_and_dump)
        indexeddb_results = search_indexeddb_across_profiles(args.search_and_dump)
        
        # Combine all profiles that have any matching data
        all_profiles = set()
        all_profiles.update(localStorage_results.keys())
        all_profiles.update(cookies_results.keys())
        all_profiles.update(indexeddb_results.keys())
        
        if not all_profiles:
            print(f"❌ No websites found containing '{args.search_and_dump}'")
            return
        
        total_sites_dumped = 0
        
        for profile in sorted(all_profiles):
            print(f"\n🏢 PROFILE: {profile}")
            print("=" * 80)
            
            profile_path = f"{base_chrome_path}{profile}/"
            chrome_db_path = f"{base_chrome_path}{profile}/Local Storage/leveldb/"
            
            # Dump localStorage data
            if profile in localStorage_results:
                for origin in localStorage_results[profile]:
                    print(f"\n🗄️  localStorage: {origin}")
                    print("-" * 60)
                    
                    data = extract_origin_data(chrome_db_path, origin)
                    if data:
                        for key, value in data.items():
                            if key and value:
                                print(f"📝 {key}")
                                try:
                                    parsed_json = json.loads(value)
                                    print(f"💾 {json.dumps(parsed_json, indent=2)}")
                                except:
                                    if args.full or len(value) <= 200:
                                        print(f"💾 {value}")
                                    else:
                                        print(f"💾 {value[:200]}... (truncated, {len(value)} chars total)")
                                print()
                        total_sites_dumped += 1
                    else:
                        print("❌ No localStorage data found")
            
            # Dump cookies data
            if profile in cookies_results:
                for host in cookies_results[profile]:
                    print(f"\n🍪 Cookies: {host}")
                    print("-" * 60)
                    
                    data = extract_cookies_data(profile_path, host)
                    if data:
                        for cookie_name, cookie_data in data.items():
                            print(f"📝 {cookie_name}")
                            print(f"💾 Value: {cookie_data['value']}")
                            print(f"🏠 Host: {cookie_data['host']}")
                            print(f"📍 Path: {cookie_data['path']}")
                            print(f"🔒 Secure: {cookie_data['secure']} | HTTP-Only: {cookie_data['httponly']}")
                            print()
                        total_sites_dumped += 1
                    else:
                        print("❌ No cookie data found")
            
            # Dump IndexedDB data  
            if profile in indexeddb_results:
                for origin in indexeddb_results[profile]:
                    print(f"\n💾 IndexedDB: {origin}")
                    print("-" * 60)
                    
                    data = extract_indexeddb_data(profile_path, origin, args.full)
                    if data:
                        for key, value in data.items():
                            if key and value:
                                print(f"📝 {key}")
                                try:
                                    parsed_json = json.loads(value)
                                    print(f"💾 {json.dumps(parsed_json, indent=2)}")
                                except:
                                    if args.full or len(value) <= 200:
                                        print(f"💾 {value}")
                                    else:
                                        print(f"💾 {value[:200]}... (truncated, {len(value)} chars total)")
                                print()
                        total_sites_dumped += 1
                    else:
                        print("❌ No IndexedDB data found")
        
        print("\n" + "=" * 100)
        print(f"✅ DUMP COMPLETE: Extracted data from {total_sites_dumped} storage locations across {len(all_profiles)} profiles")
        print(f"🔍 Search term: '{args.search_and_dump}'")
        return
    
    if args.list_cookies:
        print("🔍 Scanning for websites with cookies...")
        available_profiles = get_available_profiles()
        profile_path = f"{base_chrome_path}{args.profile}/"
        origins = list_cookies_origins(profile_path)
        
        if origins:
            print(f"\n🍪 Found {len(origins)} websites with cookies in profile '{args.profile}':\n")
            for i, origin in enumerate(origins, 1):
                print(f"{i:3d}. {origin}")
        else:
            print("❌ No cookie data found")
        return
    
    if args.list_indexeddb:
        print("🔍 Scanning for websites with IndexedDB data...")
        available_profiles = get_available_profiles()
        profile_path = f"{base_chrome_path}{args.profile}/"
        origins = list_indexeddb_origins(profile_path)
        
        if origins:
            print(f"\n💾 Found {len(origins)} websites with IndexedDB data in profile '{args.profile}':\n")
            for i, origin in enumerate(origins, 1):
                print(f"{i:3d}. {origin}")
        else:
            print("❌ No IndexedDB data found")
        return
    
    if args.extract_cookies:
        print(f"🍪 Extracting cookies for: {args.extract_cookies}")
        print("=" * 60)
        available_profiles = get_available_profiles()
        profile_path = f"{base_chrome_path}{args.profile}/"
        
        data = extract_cookies_data(profile_path, args.extract_cookies)
        
        if data:
            for cookie_name, cookie_data in data.items():
                print(f"\n📝 Cookie: {cookie_name}")
                print(f"💾 Value: {cookie_data['value']}")
                print(f"🏠 Host: {cookie_data['host']}")
                print(f"📍 Path: {cookie_data['path']}")
                print(f"🔒 Secure: {cookie_data['secure']}")
                print(f"🚫 HTTP-Only: {cookie_data['httponly']}")
        else:
            print(f"❌ No cookies found for: {args.extract_cookies}")
        return
    
    if args.extract_indexeddb:
        print(f"💾 Extracting IndexedDB data for: {args.extract_indexeddb}")
        print("=" * 60)
        available_profiles = get_available_profiles()
        profile_path = f"{base_chrome_path}{args.profile}/"
        
        data = extract_indexeddb_data(profile_path, args.extract_indexeddb, args.full)
        
        if data:
            for key, value in data.items():
                if key and value:
                    print(f"\n📝 Key: {key}")
                    # Try to parse as JSON for better formatting
                    try:
                        parsed_json = json.loads(value)
                        print(f"💾 Value: {json.dumps(parsed_json, indent=2)}")
                    except:
                        # If not JSON, show as string
                        if args.full or len(value) <= 500:
                            print(f"💾 Value: {value}")
                        else:
                            print(f"💾 Value: {value[:500]}...")
                            print(f"    (Truncated - use --full to see complete value. Length: {len(value)} chars)")
        else:
            print(f"❌ No IndexedDB data found for: {args.extract_indexeddb}")
        return
    
    # Check if requested profile exists
    available_profiles = get_available_profiles()
    if args.profile not in available_profiles:
        print(f"❌ Profile '{args.profile}' not found or has no localStorage data")
        print("Available profiles:")
        for profile in available_profiles:
            print(f"  - {profile}")
        sys.exit(1)
    
    chrome_db_path = f"{base_chrome_path}{args.profile}/Local Storage/leveldb/"
    
    if not os.path.exists(chrome_db_path):
        print(f"❌ Chrome localStorage database not found at: {chrome_db_path}")
        sys.exit(1)
    
    if args.list:
        print("🔍 Scanning for websites with localStorage data...")
        origins = list_origins(chrome_db_path)
        
        if origins:
            print(f"\n📋 Found {len(origins)} websites with localStorage data:\n")
            for i, origin in enumerate(origins, 1):
                print(f"{i:3d}. {origin}")
        else:
            print("❌ No localStorage data found")
    
    elif args.extract:
        print(f"📱 Extracting localStorage data for: {args.extract}")
        print("=" * 60)
        
        data = extract_origin_data(chrome_db_path, args.extract)
        
        if data:
            for key, value in data.items():
                if key and value:
                    # Filter by specific key if requested
                    if args.key and key != args.key:
                        continue
                        
                    print(f"\n📝 Key: {key}")
                    # Try to parse as JSON for better formatting
                    try:
                        parsed_json = json.loads(value)
                        print(f"💾 Value: {json.dumps(parsed_json, indent=2)}")
                    except:
                        # If not JSON, show as string
                        if args.full or len(value) <= 500:
                            print(f"💾 Value: {value}")
                        else:
                            print(f"💾 Value: {value[:500]}...")
                            print(f"    (Truncated - use --full to see complete value. Length: {len(value)} chars)")
        else:
            print(f"❌ No localStorage data found for: {args.extract}")
    
    else:
        print("📊 Chrome Storage Extractor - Extract data from localStorage, cookies, and IndexedDB")
        print("\n🔍 List data:")
        print("  --list              List localStorage websites")
        print("  --list-cookies      List websites with cookies")  
        print("  --list-indexeddb    List websites with IndexedDB data")
        print("\n📦 Extract data:")
        print("  --extract <website>         Extract localStorage data")
        print("  --extract-cookies <host>    Extract cookies for host")
        print("  --extract-indexeddb <site>  Extract IndexedDB data")
        print("\n🔎 Search across all profiles:")
        print("  --search <term>             Search all storage types")
        print("  --search <term> -t cookies  Search only cookies")
        print("  --search-and-dump <term>    Search and extract ALL data from matching sites")
        print("\n💡 Examples:")
        print("  python extract_localstorage.py --search github")
        print("  python extract_localstorage.py --search-and-dump github")
        print("  python extract_localstorage.py --list-cookies -p 'Profile 2'")
        print("  python extract_localstorage.py --extract-cookies google.com")
        print("\n⚙️  Configuration:")
        print("  Set CHROME_USER_DATA_PATH in .env file to specify Chrome User Data directory")
        print("  Copy .env.example to .env and update the path for your system")

if __name__ == "__main__":
    main()