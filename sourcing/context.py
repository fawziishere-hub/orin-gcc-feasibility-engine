"""Shell context shared by every page (nav counters)."""


def shell(request):
    try:
        from .models import Candidate

        pool_count = Candidate.objects.count()
    except Exception:  # noqa: BLE001 — a bad DB must not break page chrome
        pool_count = 0
    return {"pool_count": pool_count}
