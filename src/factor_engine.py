import json
from pathlib import Path
from typing import Dict, List, Any, Optional
from .sandbox import sandbox
from .duckdb_client import duckdb_client


class FactorEngine:
    def __init__(self):
        self.factors_dir = Path("factors")
        self.factors_dir.mkdir(exist_ok=True)
        self.factors: Dict[str, Dict[str, Any]] = {}
        self._load_factors()

    def _load_factors(self) -> None:
        for factor_file in self.factors_dir.glob("*.json"):
            with open(factor_file, "r", encoding="utf-8") as f:
                factor_def = json.load(f)
                self._register_factor(factor_def)

    def _register_factor(self, factor_def: Dict[str, Any]) -> None:
        name = factor_def["name"]
        code = factor_def["code"]
        try:
            func = sandbox.compile_factor_function(code)
            factor_def["func"] = func
            self.factors[name] = factor_def
            
            duckdb_client.register_udf(
                name=f"factor_{name}",
                func=func,
                return_type=factor_def.get("return_type", "DOUBLE"),
                parameters=factor_def.get("parameters", ["DOUBLE[]", "DOUBLE[]", "BIGINT[]"])
            )
        except Exception as e:
            print(f"Failed to register factor {name}: {e}")

    def add_factor(self, name: str, code: str, description: str = "", 
                   return_type: str = "DOUBLE", parameters: List[str] = None) -> None:
        if parameters is None:
            parameters = ["DOUBLE[]", "DOUBLE[]", "BIGINT[]"]
        
        factor_def = {
            "name": name,
            "code": code,
            "description": description,
            "return_type": return_type,
            "parameters": parameters
        }
        
        self._register_factor(factor_def)
        
        factor_file = self.factors_dir / f"{name}.json"
        with open(factor_file, "w", encoding="utf-8") as f:
            json.dump(factor_def, f, indent=2)

    def remove_factor(self, name: str) -> bool:
        if name not in self.factors:
            return False
        
        del self.factors[name]
        factor_file = self.factors_dir / f"{name}.json"
        if factor_file.exists():
            factor_file.unlink()
        return True

    def get_factor_names(self) -> List[str]:
        return list(self.factors.keys())

    def get_factor_info(self, name: str) -> Optional[Dict[str, Any]]:
        if name not in self.factors:
            return None
        factor = self.factors[name]
        return {
            "name": factor["name"],
            "description": factor.get("description", ""),
            "return_type": factor.get("return_type", "DOUBLE"),
            "parameters": factor.get("parameters", [])
        }

    def calculate_factors(self, symbol: str, current_tick: Dict[str, Any], 
                          recent_ticks: List[Dict[str, Any]]) -> Dict[str, float]:
        results = {}
        
        all_ticks = recent_ticks + [current_tick]
        
        prices = [t["price"] for t in all_ticks]
        volumes = [t["volume"] for t in all_ticks]
        timestamps = [i for i in range(len(all_ticks))]
        
        for name, factor_def in self.factors.items():
            try:
                func = factor_def["func"]
                result = sandbox.execute_factor(func, prices, volumes, timestamps)
                results[name] = float(result)
            except Exception as e:
                results[name] = None
                print(f"Error calculating factor {name}: {e}")
        
        return results


factor_engine = FactorEngine()
