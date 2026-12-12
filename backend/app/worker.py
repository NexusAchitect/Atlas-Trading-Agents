import logging

from app.workers.loop import autonomous, maintain, run, tick

logging.basicConfig(level=logging.INFO, format='{"level":"%(levelname)s","message":"%(message)s"}')

__all__ = ["autonomous", "maintain", "run", "tick"]

if __name__ == "__main__":
    run()
