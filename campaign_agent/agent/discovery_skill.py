"""Reviewed workflow guidance for the bounded discovery capability, never effect authority."""
GUIDANCE=(
    'This request enables agent-video-discovery/v1 for one search query and one page of up to ten candidates. '
    'Use the saved product task and exact reviewed Knowledge to propose a viewing context and useful YouTube search terms. '
    'Call discover_videos with query, context, reason and exact evidence quotes. Never invent video identities. '
    'If a material product task is missing or sources conflict, ask_brief_question instead. '
    'Honor the explicit query, country and language options; these are campaign preferences, not viewer identity. '
    'A search is candidate retrieval, not verified task fit, ad inventory or permission to scan. '
    'Returned API metadata is not model context. Do not request or infer titles, descriptions, statistics or fit scores. '
    'Only application commands can execute the saved plan under current metadata authorization/quota. '
    'No Gemini scan, approval, generation or delivery is granted. '
)
