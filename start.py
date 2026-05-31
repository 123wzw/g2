import uvicorn
from config import config


if __name__ == "__main__":
    uvicorn.run(
        "src.main:app",
        host=config["api"]["host"],
        port=config["api"]["port"],
        reload=True
    )
