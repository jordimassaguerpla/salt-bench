"""Workaround for SSL initialization failure in mini-SWE-agent."""

import litellm

from minisweagent.run.benchmarks.swebench import app

if __name__ == "__main__":
    app()

