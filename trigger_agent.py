import requests
import sys

API_URL = "http://localhost:8000"

def trigger_agent():
    # 1. Set Goal
    goal = "Open CorelDRAW, create a new document and draw the Nike logo"
    print(f"Setting goal: {goal}")
    
    try:
        response = requests.post(
            f"{API_URL}/api/v1/agent/goal",
            json={
                "goal": goal,
                "mode": "autonomous"
            }
        )
        response.raise_for_status()
        print(f"Goal set: {response.json()}")
    except Exception as e:
        print(f"Failed to set goal: {e}")
        return

    # 2. Start Agent
    print("Starting agent...")
    try:
        response = requests.post(f"{API_URL}/api/v1/agent/start")
        response.raise_for_status()
        print(f"Agent started: {response.json()}")
    except Exception as e:
        print(f"Failed to start agent: {e}")

if __name__ == "__main__":
    trigger_agent()
