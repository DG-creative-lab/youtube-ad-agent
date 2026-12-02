"""Check the versioned qualified-action specification without opening product state."""
import json
from pathlib import Path

from campaign_agent.domain.qualified_actions import validate_qualified_action_contract


def main():
    path = Path(__file__).resolve().parents[1] / 'campaign_agent/contracts/qualified-demo-action-v1.json'
    value = json.loads(path.read_text())
    print(json.dumps({'schema': value['schema'], 'sha256': validate_qualified_action_contract(value),
                      'participant_collection': False, 'generation_installed': False}))


if __name__ == '__main__':
    main()
