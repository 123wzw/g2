import threading
import uvicorn
from datetime import datetime
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field
from fastapi import FastAPI, HTTPException, Query
from .redis_client import redis_client
from .duckdb_client import duckdb_client
from .factor_engine import factor_engine
from .consumer import MultiConsumer, get_shard_for_symbol
from .task_manager import task_manager
from config import config


app = FastAPI(title="Stock Factor Calculation Service", version="1.0.0")


class TickData(BaseModel):
    symbol: str = Field(..., description="Stock symbol")
    price: float = Field(..., gt=0, description="Stock price")
    volume: int = Field(..., ge=0, description="Trading volume")
    timestamp: Optional[str] = Field(None, description="ISO format timestamp")


class FactorDefinition(BaseModel):
    name: str = Field(..., description="Factor name")
    code: str = Field(..., description="Python code with calculate() function")
    description: Optional[str] = Field("", description="Factor description")
    return_type: Optional[str] = Field("DOUBLE", description="Return type")
    parameters: Optional[List[str]] = Field(
        ["DOUBLE[]", "DOUBLE[]", "BIGINT[]"],
        description="Parameter types"
    )


class FactorResponse(BaseModel):
    name: str
    description: str
    return_type: str
    parameters: List[str]


class BacktestRequest(BaseModel):
    symbol: str = Field(..., description="Stock symbol to backtest")
    factor_name: str = Field(..., description="Factor name to use for trading signals")
    initial_capital: float = Field(100000, gt=0, description="Initial capital amount")
    stop_loss: float = Field(0.05, ge=0, le=1, description="Stop loss percentage (0-1)")
    start_date: Optional[str] = Field(None, description="Start date (ISO format)")
    end_date: Optional[str] = Field(None, description="End date (ISO format)")


@app.get("/")
async def root():
    return {"message": "Stock Factor Calculation Service"}


@app.post("/ticks", status_code=201)
async def receive_tick(tick: TickData):
    if not tick.timestamp:
        tick.timestamp = datetime.now().isoformat()
    
    tick_dict = tick.model_dump()
    tick_dict["price"] = str(tick_dict["price"])
    tick_dict["volume"] = str(tick_dict["volume"])
    
    message_id = redis_client.add_tick(tick_dict)
    
    shard = get_shard_for_symbol(tick.symbol, config["consumer"]["num_shards"])
    
    return {
        "status": "accepted",
        "message_id": message_id,
        "shard": shard
    }


@app.post("/ticks/batch", status_code=201)
async def receive_ticks_batch(ticks: List[TickData]):
    message_ids = []
    
    for tick in ticks:
        if not tick.timestamp:
            tick.timestamp = datetime.now().isoformat()
        
        tick_dict = tick.model_dump()
        tick_dict["price"] = str(tick_dict["price"])
        tick_dict["volume"] = str(tick_dict["volume"])
        
        msg_id = redis_client.add_tick(tick_dict)
        message_ids.append(msg_id)
    
    return {
        "status": "accepted",
        "count": len(message_ids),
        "message_ids": message_ids
    }


@app.post("/factors", status_code=201)
async def register_factor(factor_def: FactorDefinition):
    try:
        factor_engine.add_factor(
            name=factor_def.name,
            code=factor_def.code,
            description=factor_def.description,
            return_type=factor_def.return_type,
            parameters=factor_def.parameters
        )
        return {"status": "registered", "factor": factor_def.name}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/factors", response_model=List[FactorResponse])
async def list_factors():
    factors = []
    for name in factor_engine.get_factor_names():
        info = factor_engine.get_factor_info(name)
        if info:
            factors.append(FactorResponse(**info))
    return factors


@app.get("/factors/{name}")
async def get_factor(name: str):
    info = factor_engine.get_factor_info(name)
    if not info:
        raise HTTPException(status_code=404, detail="Factor not found")
    return info


@app.delete("/factors/{name}")
async def delete_factor(name: str):
    if not factor_engine.remove_factor(name):
        raise HTTPException(status_code=404, detail="Factor not found")
    return {"status": "deleted", "factor": name}


@app.get("/factors/data")
async def query_factor_data(
    symbol: str = Query(..., description="Stock symbol"),
    start: Optional[str] = Query(None, description="Start timestamp (ISO)"),
    end: Optional[str] = Query(None, description="End timestamp (ISO)")
):
    try:
        data = duckdb_client.query_factors(symbol, start, end)
        return {
            "symbol": symbol,
            "count": len(data),
            "data": data
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/health")
async def health_check():
    return {"status": "healthy", "timestamp": datetime.now().isoformat()}


@app.post("/backtest", status_code=202)
async def submit_backtest(request: BacktestRequest):
    available_factors = factor_engine.get_factor_names()
    if request.factor_name not in available_factors:
        raise HTTPException(
            status_code=404,
            detail=f"Factor '{request.factor_name}' not found. Available factors: {available_factors}"
        )
    
    task_id = task_manager.submit_backtest(
        symbol=request.symbol,
        factor_name=request.factor_name,
        initial_capital=request.initial_capital,
        stop_loss=request.stop_loss,
        start_date=request.start_date,
        end_date=request.end_date
    )
    
    return {
        "status": "accepted",
        "task_id": task_id,
        "message": "Backtest task submitted successfully"
    }


@app.get("/backtest/{task_id}")
async def get_backtest_status(task_id: str):
    status = task_manager.get_task_status(task_id)
    if not status:
        raise HTTPException(status_code=404, detail="Task not found")
    return status


@app.get("/backtest")
async def list_backtests(limit: int = Query(100, ge=1, le=500, description="Maximum number of tasks to return")):
    tasks = task_manager.list_tasks(limit=limit)
    return {
        "count": len(tasks),
        "tasks": tasks
    }


@app.on_event("startup")
async def startup_event():
    redis_client.create_consumer_group()
    
    consumer_thread = threading.Thread(
        target=lambda: MultiConsumer().start(),
        daemon=True
    )
    consumer_thread.start()


def main():
    uvicorn.run(
        "src.main:app",
        host=config["api"]["host"],
        port=config["api"]["port"],
        reload=True
    )


if __name__ == "__main__":
    main()
