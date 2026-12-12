"""Explicit draft authority for one buyer request; model text cannot grant it."""

DRAFT_PERMISSIONS = ('none', 'placements', 'instruction_test', 'knowledge', 'brief')
WRITE_TOOLS = {'discover_videos':'brief', 'save_scene_assessment': 'brief', 'save_campaign_brief': 'brief', 'prepare_campaign_handoff': 'brief', 'propose_knowledge': 'knowledge', 'save_placement_draft': 'placements', 'prepare_next_test': 'instruction_test',
               'apply_instruction_finding': 'instruction_test'}


def permits(source, tool):
    required = WRITE_TOOLS.get(tool)
    return required is None or source.get('draft_permission', 'none') == required
