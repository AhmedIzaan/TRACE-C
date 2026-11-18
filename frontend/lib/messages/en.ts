// English screen text (T3.9, A7). One flat list: key -> text. A new language is a file with the same keys. Group keys by screen: `<screen>.<what>`.
// `{name}` is replaced by a value passed to `t`. Keep sentences whole (never glue half-sentences together): word order differs between languages.

export const en = {
  // the applicant's list of applications
  "applications.title": "Your applications",
  "applications.login": "Log in to see your applications",
  "applications.login.button": "Log in",
  "applications.error.what": "your applications",
  "applications.empty.title": "No applications yet",
  "applications.empty.text": "Start one from the county's page.",
  "applications.empty.button": "See permit types",
  "applications.last_saved": "last saved",
  "applications.updated": "updated",
  "applications.continue": "Continue",
  "applications.open": "Open",
  "applications.meta": "{record}{when} {time}",
  "applications.items.one": "{n} application",
  "applications.items.many": "{n} applications",

  // whose move it is on an application
  "turn.applicant": "Your turn.",
  "turn.applicant.corrections_sent": "Your turn: the county asked for changes.",
  "turn.applicant.returned": "Your turn: the county returned it.",
  "turn.none.approved": "Done.",
  "turn.none": "Closed.",
  "turn.county.in_review": "With the county's reviewers.",
  "turn.county": "With the county.",

  // the application's history, one line per event
  "event.draft_created": "You started the application.",
  "event.submitted": "You submitted it.",
  "event.submitted.record": "You submitted it ({record}).",
  "event.state_changed": "Now: {state}.",
  "event.state_changed.unknown": "Status changed.",
  "event.file_uploaded.you": "You added {name}{slot}.",
  "event.file_uploaded.county": "Added {name}{slot}.",
  "event.file_deleted.you": "You removed {name}{slot}.",
  "event.file_deleted.county": "Removed {name}{slot}.",
  "event.a_file": "a file",
  "event.slot": " ({slot})",

  // the application's status, in the applicant's words
  "state.draft": "Draft",
  "state.submitted": "Submitted",
  "state.processing": "Submitted",
  "state.intake": "Being checked",
  "state.in_review": "In review",
  "state.corrections_sent": "Corrections requested",
  "state.resubmitted": "Resubmitted",
  "state.approved": "Approved",
  "state.returned": "Returned",
  "state.withdrawn": "Withdrawn",
  "state.expired": "Expired",
} as const;

export type MessageKey = keyof typeof en;
