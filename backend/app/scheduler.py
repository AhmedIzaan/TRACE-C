"""The scheduler: a small loop (compose service `scheduler`) that runs the periodic tasks every SCHEDULER_INTERVAL
seconds (30). Today: enqueue `send_outbox`, so no outbox row is ever stuck (a missed trigger, a restart, a retry that
became due), delete expired login sessions and tokens (`auth.purge_expired`), mail the county admins before a support grant ends
(`support.notify_expiring`) and delete finished invitations older than 30 days (`members.purge_old_invitations`). Later tickets add timeouts and due dates to TASKS.

    python -m app.scheduler
"""
import logging
import time

from . import auth, budget, config, members, outbox, reminders, storage, support, workflow

log = logging.getLogger("scheduler")

TASKS = [outbox.trigger, auth.purge_expired, support.notify_expiring, members.purge_old_invitations, storage.purge_abandoned_uploads, workflow.recover_stale, workflow.mark_overdue, budget.notify_counties, reminders.notify_due_soon, reminders.send_digests]     # each is a function with no arguments; one that raises is logged and the others still run


def tick():
    for task in TASKS:
        try:
            task()
        except Exception:
            log.exception("scheduler task %s failed", task.__name__)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    log.info("scheduler started, every %s s", config.SCHEDULER_INTERVAL)
    while True:
        tick()
        time.sleep(config.SCHEDULER_INTERVAL)
