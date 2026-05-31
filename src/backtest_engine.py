import math
from typing import Dict, List, Any, Optional, Tuple
from dataclasses import dataclass, field
from datetime import datetime
from .duckdb_client import duckdb_client
from .factor_engine import factor_engine
from .postgres_client import TaskStatus


@dataclass
class Position:
    symbol: str
    shares: int = 0
    entry_price: float = 0.0
    entry_date: Optional[str] = None


@dataclass
class Trade:
    symbol: str
    action: str
    shares: int
    price: float
    date: str
    reason: str


@dataclass
class Portfolio:
    cash: float
    positions: Dict[str, Position] = field(default_factory=dict)
    trades: List[Trade] = field(default_factory=list)
    equity_curve: List[Dict[str, Any]] = field(default_factory=list)
    daily_holdings: List[Dict[str, Any]] = field(default_factory=list)

    @property
    def total_value(self) -> float:
        return self.cash + sum(
            pos.shares * pos.entry_price for pos in self.positions.values()
        )


class BacktestEngine:
    def __init__(
        self,
        symbol: str,
        factor_name: str,
        initial_capital: float,
        stop_loss: float,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ):
        self.symbol = symbol
        self.factor_name = factor_name
        self.initial_capital = initial_capital
        self.stop_loss = stop_loss
        self.start_date = start_date
        self.end_date = end_date
        self.portfolio = Portfolio(cash=initial_capital)

    def load_historical_data(self) -> List[Dict[str, Any]]:
        data = duckdb_client.query_factors(
            self.symbol, self.start_date, self.end_date
        )
        if not data:
            raise ValueError(f"No historical data found for symbol: {self.symbol}")
        return data

    def _calculate_factor_signal(self, factor_value: float, history: List[Dict[str, Any]]) -> str:
        if factor_value is None:
            return "hold"

        recent_factors = [
            d.get("factors", {}).get(self.factor_name)
            for d in history[-10:]
            if d.get("factors", {}).get(self.factor_name) is not None
        ]

        if len(recent_factors) < 2:
            return "hold"

        avg_factor = sum(recent_factors) / len(recent_factors)
        std_factor = (
            sum((f - avg_factor) ** 2 for f in recent_factors) / len(recent_factors)
        ) ** 0.5

        if std_factor == 0:
            return "hold"

        z_score = (factor_value - avg_factor) / std_factor

        if z_score > 1.0:
            return "buy"
        elif z_score < -1.0:
            return "sell"
        else:
            return "hold"

    def _check_stop_loss(self, current_price: float, position: Position) -> bool:
        if position.shares == 0:
            return False

        loss_pct = (current_price - position.entry_price) / position.entry_price
        return loss_pct < -self.stop_loss

    def _execute_buy(self, date: str, price: float, reason: str = "signal") -> None:
        if self.portfolio.cash < price:
            return

        max_shares = int(self.portfolio.cash // price)
        if max_shares <= 0:
            return

        cost = max_shares * price
        self.portfolio.cash -= cost

        if self.symbol in self.portfolio.positions:
            position = self.portfolio.positions[self.symbol]
            total_shares = position.shares + max_shares
            total_cost = position.shares * position.entry_price + cost
            position.entry_price = total_cost / total_shares
            position.shares = total_shares
        else:
            self.portfolio.positions[self.symbol] = Position(
                symbol=self.symbol,
                shares=max_shares,
                entry_price=price,
                entry_date=date,
            )

        self.portfolio.trades.append(
            Trade(
                symbol=self.symbol,
                action="buy",
                shares=max_shares,
                price=price,
                date=date,
                reason=reason,
            )
        )

    def _execute_sell(self, date: str, price: float, reason: str = "signal") -> None:
        if self.symbol not in self.portfolio.positions:
            return

        position = self.portfolio.positions[self.symbol]
        if position.shares == 0:
            return

        proceeds = position.shares * price
        self.portfolio.cash += proceeds

        self.portfolio.trades.append(
            Trade(
                symbol=self.symbol,
                action="sell",
                shares=position.shares,
                price=price,
                date=date,
                reason=reason,
            )
        )

        del self.portfolio.positions[self.symbol]

    def run(self) -> Dict[str, Any]:
        historical_data = self.load_historical_data()

        history = []

        for idx, data_point in enumerate(historical_data):
            date = str(data_point.get("timestamp", ""))
            price = float(data_point.get("price", 0.0))
            factors = data_point.get("factors", {})
            factor_value = factors.get(self.factor_name) if isinstance(factors, dict) else None

            history.append(data_point)

            position = self.portfolio.positions.get(self.symbol)
            if position and position.shares > 0:
                if self._check_stop_loss(price, position):
                    self._execute_sell(date, price, reason="stop_loss")

            if factor_value is not None and len(history) >= 10:
                signal = self._calculate_factor_signal(factor_value, history)

                if signal == "buy":
                    if self.symbol not in self.portfolio.positions:
                        self._execute_buy(date, price, reason="signal")
                elif signal == "sell":
                    if self.symbol in self.portfolio.positions:
                        self._execute_sell(date, price, reason="signal")

            position_value = sum(
                pos.shares * price for pos in self.portfolio.positions.values()
            )
            total_equity = self.portfolio.cash + position_value

            self.portfolio.equity_curve.append(
                {"date": date, "equity": total_equity, "price": price}
            )

            self.portfolio.daily_holdings.append(
                {
                    "date": date,
                    "cash": self.portfolio.cash,
                    "shares": position.shares if position else 0,
                    "position_value": position_value,
                    "total_equity": total_equity,
                    "factor_value": factor_value,
                }
            )

        if self.symbol in self.portfolio.positions:
            last_price = historical_data[-1]["price"]
            last_date = str(historical_data[-1]["timestamp"])
            self._execute_sell(last_date, last_price, reason="end_of_backtest")

        return self._generate_report()

    def _generate_report(self) -> Dict[str, Any]:
        if not self.portfolio.equity_curve:
            return {
                "final_capital": self.initial_capital,
                "total_return": 0.0,
                "total_trades": 0,
                "win_rate": 0.0,
                "max_drawdown": 0.0,
                "sharpe_ratio": 0.0,
                "daily_holdings": [],
                "equity_curve": [],
                "trade_history": [],
            }

        final_equity = self.portfolio.equity_curve[-1]["equity"]
        total_return = (final_equity - self.initial_capital) / self.initial_capital * 100

        total_trades = len(self.portfolio.trades)
        winning_trades = sum(
            1
            for t in self.portfolio.trades
            if t.action == "sell" and t.reason != "end_of_backtest"
        )
        win_rate = (
            (winning_trades / (total_trades / 2) * 100) if total_trades > 0 else 0.0
        )

        peak = self.initial_capital
        max_drawdown = 0.0
        for point in self.portfolio.equity_curve:
            equity = point["equity"]
            if equity > peak:
                peak = equity
            drawdown = (peak - equity) / peak * 100
            if drawdown > max_drawdown:
                max_drawdown = drawdown

        returns = []
        for i in range(1, len(self.portfolio.equity_curve)):
            prev = self.portfolio.equity_curve[i - 1]["equity"]
            curr = self.portfolio.equity_curve[i]["equity"]
            if prev > 0:
                returns.append((curr - prev) / prev)

        if returns:
            avg_return = sum(returns) / len(returns)
            std_return = (
                sum((r - avg_return) ** 2 for r in returns) / len(returns)
            ) ** 0.5
            sharpe_ratio = (
                (avg_return / std_return) * math.sqrt(252) if std_return > 0 else 0.0
            )
        else:
            sharpe_ratio = 0.0

        return {
            "final_capital": final_equity,
            "total_return": total_return,
            "total_trades": total_trades,
            "win_rate": win_rate,
            "max_drawdown": max_drawdown,
            "sharpe_ratio": sharpe_ratio,
            "daily_holdings": self.portfolio.daily_holdings,
            "equity_curve": self.portfolio.equity_curve,
            "trade_history": [
                {
                    "symbol": t.symbol,
                    "action": t.action,
                    "shares": t.shares,
                    "price": t.price,
                    "date": t.date,
                    "reason": t.reason,
                }
                for t in self.portfolio.trades
            ],
        }


def run_backtest_task(
    task_id: str,
    symbol: str,
    factor_name: str,
    initial_capital: float,
    stop_loss: float,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> None:
    from .postgres_client import postgres_client

    try:
        postgres_client.update_task_status(task_id, TaskStatus.RUNNING)

        engine = BacktestEngine(
            symbol=symbol,
            factor_name=factor_name,
            initial_capital=initial_capital,
            stop_loss=stop_loss,
            start_date=start_date,
            end_date=end_date,
        )

        results = engine.run()

        postgres_client.update_task_status(
            task_id,
            TaskStatus.COMPLETED,
            final_capital=results["final_capital"],
            total_return=results["total_return"],
            total_trades=results["total_trades"],
            win_rate=results["win_rate"],
            max_drawdown=results["max_drawdown"],
            sharpe_ratio=results["sharpe_ratio"],
            daily_holdings=results["daily_holdings"],
            equity_curve=results["equity_curve"],
            trade_history=results["trade_history"],
        )

    except Exception as e:
        postgres_client.update_task_status(
            task_id, TaskStatus.FAILED, error_message=str(e)
        )
        raise
