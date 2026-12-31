def to_pdgalive_link(event_id: int) -> str:
    return f"https://www.pdga.com/apps/tournament/live/event?eventId={event_id}"

def dgscene_url_to_course_id(dgscene_url: str) -> int:
    try:
        return int(dgscene_url.split('/course/')[1].split('/')[0])
    except:
        return -1