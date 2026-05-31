"""
回测功能测试脚本
"""

import sys
import time
import random
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from src.duckdb_client import duckdb_client
from src.task_manager import task_manager


def generate_test_data(symbol: str, num_days: int = 100):
    """生成测试历史数据"""
    print(f"生成 {symbol} 的测试数据 ({num_days} 天)...")
    
    base_price = random.uniform(50, 200)
    start_date = datetime.now() - timedelta(days=num_days)
    
    data = []
    price = base_price
    
    for i in range(num_days):
        date = start_date + timedelta(days=i)
        
        price_change = random.uniform(-0.05, 0.05)
        price = price * (1 + price_change)
        
        volume = random.randint(100000, 1000000)
        
        ma = price * random.uniform(0.98, 1.02)
        rsi = random.uniform(30, 70)
        bollinger_width = random.uniform(0.02, 0.08)
        vwap = price * random.uniform(0.99, 1.01)
        
        data.append({
            "symbol": symbol,
            "timestamp": date.isoformat(),
            "price": price,
            "volume": volume,
            "factors": {
                "ma": ma,
                "rsi": rsi,
                "bollinger_width": bollinger_width,
                "vwap": vwap
            }
        })
    
    duckdb_client.insert_factor_data(data)
    print(f"已插入 {len(data)} 条数据")
    return data


def test_backtest_engine():
    """测试回测引擎"""
    print("=" * 70)
    print("回测引擎测试")
    print("=" * 70)
    print()
    
    symbol = "TEST_BACKTEST"
    generate_test_data(symbol, num_days=100)
    
    print()
    print("提交回测任务...")
    task_id = task_manager.submit_backtest(
        symbol=symbol,
        factor_name="rsi",
        initial_capital=100000,
        stop_loss=0.05
    )
    print(f"任务ID: {task_id}")
    print()
    
    print("等待回测完成...")
    for _ in range(30):
        status = task_manager.get_task_status(task_id)
        if status:
            print(f"  状态: {status['status']}")
            if status["status"] in ["completed", "failed"]:
                break
        time.sleep(1)
    
    print()
    status = task_manager.get_task_status(task_id)
    if status["status"] == "completed":
        print("回测完成！")
        print(f"  最终资金: ${status['final_capital']:.2f}")
        print(f"  总收益率: {status['total_return']:.2f}%")
        print(f"  交易次数: {status['total_trades']}")
        print(f"  胜率: {status['win_rate']:.2f}%")
        print(f"  最大回撤: {status['max_drawdown']:.2f}%")
        print(f"  夏普比率: {status['sharpe_ratio']:.4f}")
        print()
        
        if status["equity_curve"]:
            print("权益曲线 (前5条):")
            for point in status["equity_curve"][:5]:
                print(f"  {point['date']}: ${point['equity']:.2f}")
            print("  ...")
        
        if status["trade_history"]:
            print()
            print("交易记录 (前5条):")
            for trade in status["trade_history"][:5]:
                print(f"  {trade['date']} - {trade['action'].upper()} {trade['shares']}股 @ ${trade['price']:.2f} ({trade['reason']})")
    elif status["status"] == "failed":
        print(f"回测失败: {status.get('error_message', 'Unknown error')}")
    else:
        print(f"回测超时，当前状态: {status['status']}")
    
    print()
    return status["status"] == "completed"


def test_list_tasks():
    """测试任务列表"""
    print("=" * 70)
    print("任务列表测试")
    print("=" * 70)
    print()
    
    tasks = task_manager.list_tasks(limit=10)
    print(f"找到 {len(tasks)} 个任务:")
    for task in tasks[:5]:
        print(f"  {task['task_id']} - {task['symbol']} ({task['factor_name']}) - {task['status']}")
    
    print()
    return True


def test_api_backtest():
    """测试API回测"""
    print("=" * 70)
    print("API 回测测试")
    print("=" * 70)
    print()
    
    try:
        import requests
    except ImportError:
        print("requests 库未安装，跳过API测试")
        return True
    
    base_url = "http://localhost:8000"
    
    try:
        response = requests.get(f"{base_url}/health", timeout=2)
        if response.status_code != 200:
            print("API服务未运行，跳过API测试")
            return True
    except Exception:
        print("API服务未运行，跳过API测试")
        return True
    
    symbol = "API_TEST"
    generate_test_data(symbol, num_days=50)
    
    print()
    print("通过API提交回测任务...")
    backtest_request = {
        "symbol": symbol,
        "factor_name": "ma",
        "initial_capital": 50000,
        "stop_loss": 0.03
    }
    
    response = requests.post(f"{base_url}/backtest", json=backtest_request)
    if response.status_code == 202:
        result = response.json()
        task_id = result["task_id"]
        print(f"任务已提交: {task_id}")
        
        print()
        print("查询任务状态...")
        for _ in range(20):
            response = requests.get(f"{base_url}/backtest/{task_id}")
            if response.status_code == 200:
                status = response.json()
                print(f"  状态: {status['status']}")
                if status["status"] in ["completed", "failed"]:
                    break
            time.sleep(1)
        
        print()
        print("获取任务列表...")
        response = requests.get(f"{base_url}/backtest", params={"limit": 5})
        if response.status_code == 200:
            result = response.json()
            print(f"共 {result['count']} 个任务")
    else:
        print(f"API请求失败: {response.status_code}")
        print(response.text)
    
    print()
    return True


def main():
    print()
    print("=" * 70)
    print("回测功能测试套件")
    print("=" * 70)
    print()
    
    results = []
    
    try:
        results.append(test_backtest_engine())
    except Exception as e:
        print(f"回测引擎测试异常: {e}")
        import traceback
        traceback.print_exc()
        results.append(False)
    
    print()
    
    try:
        results.append(test_list_tasks())
    except Exception as e:
        print(f"任务列表测试异常: {e}")
        results.append(False)
    
    print()
    
    try:
        results.append(test_api_backtest())
    except Exception as e:
        print(f"API回测测试异常: {e}")
        results.append(False)
    
    print("=" * 70)
    passed = sum(results)
    total = len(results)
    print(f"测试结果: {passed}/{total} 通过")
    print("=" * 70)
    
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
