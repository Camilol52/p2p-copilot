"""Tests never touch the company a person may have loaded: they use another database and another state file."""
import os

os.environ["P2P_OWN_DATABASE"] = "p2p_own_test"
os.environ["P2P_WORKSPACE_FILE"] = "workspace_test.json"
