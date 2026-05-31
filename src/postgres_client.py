import json
import uuid
from datetime import datetime
from typing import Dict, Any, Optional, List
from contextlib import contextmanager
from sqlalchemy import (
    create_engine,
    Column,
    String,
    Float,
    Integer,
    DateTime,
    JSON,
    Text,
    Enum,
)
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from config import config


Base = declarative_base()


class TaskStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class BacktestResult(Base):
    __tablename__ = config["backtest"]["result_table"]

    id = Column(String, primary_key=True)
    task_id = Column(String, unique=True, index=True)
    status = Column(String, index=True)
    symbol = Column(String, index=True)
    factor_name = Column(String)
    initial_capital = Column(Float)
    stop_loss = Column(Float)
    start_date = Column(String)
    end_date = Column(String)
    created_at = Column(DateTime, default=datetime.utcnow)
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    error_message = Column(Text, nullable=True)
    final_capital = Column(Float, nullable=True)
    total_return = Column(Float, nullable=True)
    total_trades = Column(Integer, nullable=True)
    win_rate = Column(Float, nullable=True)
    max_drawdown = Column(Float, nullable=True)
    sharpe_ratio = Column(Float, nullable=True)
    daily_holdings = Column(JSON, nullable=True)
    equity_curve = Column(JSON, nullable=True)
    trade_history = Column(JSON, nullable=True)
    params = Column(JSON, nullable=True)


class PostgreSQLClient:
    def __init__(self):
        pg_config = config["postgresql"]
        self.db_url = (
            f"postgresql://{pg_config['user']}:{pg_config['password']}"
            f"@{pg_config['host']}:{pg_config['port']}/{pg_config['database']}"
        )
        self.engine = None
        self.SessionLocal = None
        self._initialize()

    def _initialize(self):
        try:
            self.engine = create_engine(self.db_url, pool_pre_ping=True)
            self.SessionLocal = sessionmaker(
                autocommit=False, autoflush=False, bind=self.engine
            )
            Base.metadata.create_all(bind=self.engine)
        except Exception as e:
            print(f"Warning: PostgreSQL connection failed: {e}")
            print("Using SQLite fallback for backtest results")
            self.db_url = "sqlite:///backtest_results.db"
            self.engine = create_engine(self.db_url)
            self.SessionLocal = sessionmaker(
                autocommit=False, autoflush=False, bind=self.engine
            )
            Base.metadata.create_all(bind=self.engine)

    @contextmanager
    def get_session(self):
        session = self.SessionLocal()
        try:
            yield session
        finally:
            session.close()

    def create_task(
        self,
        symbol: str,
        factor_name: str,
        initial_capital: float,
        stop_loss: float,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        params: Optional[Dict[str, Any]] = None,
    ) -> str:
        task_id = str(uuid.uuid4())

        with self.get_session() as session:
            result = BacktestResult(
                id=str(uuid.uuid4()),
                task_id=task_id,
                status=TaskStatus.PENDING,
                symbol=symbol,
                factor_name=factor_name,
                initial_capital=initial_capital,
                stop_loss=stop_loss,
                start_date=start_date,
                end_date=end_date,
                params=params,
            )
            session.add(result)
            session.commit()

        return task_id

    def get_task_status(self, task_id: str) -> Optional[Dict[str, Any]]:
        with self.get_session() as session:
            result = (
                session.query(BacktestResult).filter_by(task_id=task_id).first()
            )
            if not result:
                return None

            return self._result_to_dict(result)

    def _result_to_dict(self, result: BacktestResult) -> Dict[str, Any]:
        data = {
            "task_id": result.task_id,
            "status": result.status,
            "symbol": result.symbol,
            "factor_name": result.factor_name,
            "initial_capital": result.initial_capital,
            "stop_loss": result.stop_loss,
            "start_date": result.start_date,
            "end_date": result.end_date,
            "created_at": result.created_at.isoformat() if result.created_at else None,
            "started_at": result.started_at.isoformat() if result.started_at else None,
            "completed_at": result.completed_at.isoformat() if result.completed_at else None,
        }

        if result.error_message:
            data["error_message"] = result.error_message

        if result.status == TaskStatus.COMPLETED:
            data.update(
                {
                    "final_capital": result.final_capital,
                    "total_return": result.total_return,
                    "total_trades": result.total_trades,
                    "win_rate": result.win_rate,
                    "max_drawdown": result.max_drawdown,
                    "sharpe_ratio": result.sharpe_ratio,
                    "daily_holdings": result.daily_holdings,
                    "equity_curve": result.equity_curve,
                    "trade_history": result.trade_history,
                }
            )

        return data

    def update_task_status(
        self, task_id: str, status: str, **kwargs
    ) -> bool:
        with self.get_session() as session:
            result = (
                session.query(BacktestResult).filter_by(task_id=task_id).first()
            )
            if not result:
                return False

            result.status = status

            if status == TaskStatus.RUNNING:
                result.started_at = datetime.utcnow()
            elif status in [TaskStatus.COMPLETED, TaskStatus.FAILED]:
                result.completed_at = datetime.utcnow()

            for key, value in kwargs.items():
                if hasattr(result, key):
                    setattr(result, key, value)

            session.commit()
            return True

    def list_tasks(self, limit: int = 100) -> List[Dict[str, Any]]:
        with self.get_session() as session:
            results = (
                session.query(BacktestResult)
                .order_by(BacktestResult.created_at.desc())
                .limit(limit)
                .all()
            )
            return [self._result_to_dict(r) for r in results]


postgres_client = PostgreSQLClient()
