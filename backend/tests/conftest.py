"""Keep provider switches off before pytest imports application modules."""

import os

os.environ["TRAVEL_REAL_LLM_ENABLED"] = "false"
os.environ["TRAVEL_REAL_MCP_ENABLED"] = "false"
