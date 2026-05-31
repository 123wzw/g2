import queue
import threading
from typing import Dict, Any, Optional
from concurrent.futures import ThreadPoolExecutor
from config import config
from .postgres_client import postgres_client
from .backtest_engine import run_backtest_task


class TaskManager:
    def __init__(self):
        self.max_workers = config["backtest"]["max_workers"]
        self.task_queue: queue.Queue = queue.Queue()
        self.executor = ThreadPoolExecutor(max_workers=self.max_workers)
        self.running_tasks: Dict[str, bool] = {}
        self._lock = threading.Lock()
        self._start_worker()

    def _start_worker(self):
        worker_thread = threading.Thread(target=self._process_tasks, daemon=True)
        worker_thread.start()

    def _process_tasks(self):
        while True:
            try:
                task_data = self.task_queue.get()
                task_id = task_data["task_id"]

                with self._lock:
                    if task_id in self.running_tasks and self.running_tasks[task_id]:
                        self.task_queue.task_done()
                        continue
                    self.running_tasks[task_id] = True

                self.executor.submit(self._execute_task, task_data)

            except Exception as e:
                print(f"Task processing error: {e}")

    def _execute_task(self, task_data: Dict[str, Any]):
        task_id = task_data["task_id"]
        try:
            run_backtest_task(
                task_id=task_id,
                symbol=task_data["symbol"],
                factor_name=task_data["factor_name"],
                initial_capital=task_data["initial_capital"],
                stop_loss=task_data["stop_loss"],
                start_date=task_data.get("start_date"),
                end_date=task_data.get("end_date"),
            )
        finally:
            with self._lock:
                self.running_tasks[task_id] = False
            self.task_queue.task_done()

    def submit_backtest(
        self,
        symbol: str,
        factor_name: str,
        initial_capital: float,
        stop_loss: float,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> str:
        task_id = postgres_client.create_task(
            symbol=symbol,
            factor_name=factor_name,
            initial_capital=initial_capital,
            stop_loss=stop_loss,
            start_date=start_date,
            end_date=end_date,
        )

        task_data = {
            "task_id": task_id,
            "symbol": symbol,
            "factor_name": factor_name,
            "initial_capital": initial_capital,
            "stop_loss": stop_loss,
            "start_date": start_date,
            "end_date": end_date,
        }

        self.task_queue.put(task_data)

        return task_id

    def get_task_status(self, task_id: str) -> Optional[Dict[str, Any]]:
        return postgres_client.get_task_status(task_id)

    def list_tasks(self, limit: int = 100):
        return postgres_client.list_tasks(limit=limit)

    def shutdown(self):
        self.task_queue.join()
        self.executor.shutdown(wait=True)


task_manager = TaskManager()
