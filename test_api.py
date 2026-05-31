import requests
import json
import time
from datetime import datetime


BASE_URL = "http://localhost:8000"


def test_health():
    response = requests.get(f"{BASE_URL}/health")
    print("Health Check:", response.json())


def test_send_tick(symbol: str = "AAPL"):
    tick_data = {
        "symbol": symbol,
        "price": 150.5 + (time.time() % 10),
        "volume": 100000 + int(time.time() % 50000),
        "timestamp": datetime.now().isoformat()
    }
    response = requests.post(f"{BASE_URL}/ticks", json=tick_data)
    print(f"Send Tick {symbol}:", response.json())


def test_register_factor():
    factor_code = """
def calculate(prices, volumes, timestamps):
    if len(prices) < 2:
        return 0.0
    return (prices[-1] - prices[-2]) / prices[-2] * 100
"""
    
    factor_def = {
        "name": "price_change_pct",
        "code": factor_code,
        "description": "Percentage price change from previous tick"
    }
    
    response = requests.post(f"{BASE_URL}/factors", json=factor_def)
    print("Register Factor:", response.json())


def test_list_factors():
    response = requests.get(f"{BASE_URL}/factors")
    print("List Factors:")
    for factor in response.json():
        print(f"  - {factor['name']}: {factor['description']}")


def test_query_factors(symbol: str = "AAPL"):
    response = requests.get(f"{BASE_URL}/factors/data", params={"symbol": symbol})
    result = response.json()
    print(f"Query Factors for {symbol}:")
    print(f"  Count: {result['count']}")
    if result['data']:
        print(f"  Latest: {json.dumps(result['data'][-1], indent=2)[:200]}...")


def main():
    print("=" * 50)
    print("Testing Stock Factor Service API")
    print("=" * 50)
    
    test_health()
    print()
    
    test_register_factor()
    print()
    
    test_list_factors()
    print()
    
    print("Sending test ticks...")
    for symbol in ["AAPL", "GOOGL", "MSFT", "AMZN", "TSLA"]:
        for _ in range(5):
            test_send_tick(symbol)
            time.sleep(0.1)
    print()
    
    time.sleep(2)
    test_query_factors("AAPL")
    
    print()
    print("=" * 50)
    print("Test complete!")
    print("=" * 50)


if __name__ == "__main__":
    main()
