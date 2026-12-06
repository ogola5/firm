/**
 * In-app help: the three-line welcome on each home, a one-page quick guide per role, and the words
 * behind the "?" hints. Plain language; one idea per line.
 */
export type Guide = {
  /** Shown once on the home page until dismissed. */
  welcome: string[];
  /** The quick guide: the daily tasks, step by step. */
  tasks: Array<{ title: string; steps: string[] }>;
  tips: string[];
};

const FIELD: Guide = {
  welcome: [
    "\"Needs you now\" at the top lists what is waiting for you, most urgent first.",
    "Anyone free can take a new job: \"Take this job\", print the job card, go.",
    "Back at your desk, write up the visit; \"It's working again\" puts it back in service at once.",
  ],
  tasks: [
    { title: "Take a new job", steps: ["Open My jobs: new faults are under \"New: nobody has taken it yet\".", "Press Take this job. The first to take it gets it.", "Print job card and take it with you (no phone at the equipment)."] },
    { title: "Need a hand?", steps: ["Open the fault and press Call someone to help.", "Choose anyone, from any section. They are told and credited."] },
    { title: "Write up the visit", steps: ["My jobs → To write up → Write up visit.", "Enter the times from your notes, what you found, and each thing you tried: Worked / Didn't work / Partly.", "Save: it's working again. Operations confirm; your Chief Technician checks the write-up later."] },
    { title: "Share what you learnt", steps: ["After a fix, My jobs offers \"Turn your fix into a procedure\": a draft is ready.", "Check it and send it for review. Your name goes on it."] },
  ],
  tips: ["Before you go, open \"What we know\" on the fault: what worked and what didn't last time.", "Sent to another section but you are free? You can take it too."],
};

export const GUIDES: Record<string, Guide> = {
  my_reports: {
    welcome: [
      "Report a fault in a few taps: which equipment, what is wrong, the effect.",
      "\"Who should come?\" is already set to the section that looks after it; change it if you know better.",
      "When it is fixed, you confirm it works. That closes it.",
    ],
    tasks: [
      { title: "Report a fault", steps: ["Press Report a fault.", "Type the tag or describe it (\"tank 601 inlet valve\"); press Yes, this one.", "Tap what is wrong and the effect. If anyone or anything is at risk, choose Yes.", "Check who should come, then Submit report."] },
      { title: "Confirm a repair", steps: ["When maintenance says it is working again, it appears in \"Needs you now\".", "Check on site or on SCADA, then Yes, it works: close it, or say what is still wrong."] },
    ],
    tips: ["Not sure which equipment? Describe it and send it to be identified.", "Safety first: a hazard goes to the top of every list."],
  },
  my_jobs: FIELD,
  section_oversight: {
    welcome: [
      "Your people take new work themselves; you no longer have to allocate every job.",
      "\"Needs you now\" shows write-ups to check, hand-overs to approve, and anything nobody has taken for a while.",
      "Checking a write-up never holds up the repair: it is already working again.",
    ],
    tasks: [
      { title: "Check a write-up", steps: ["Open it from \"Needs you now\" or \"To check\".", "Read what was found and tried (failed attempts too).", "Write-up is good, or Ask for more detail with what is missing."] },
      { title: "Nobody has taken a job", steps: ["After the set time it appears in \"Needs you now\".", "Open it and use Give it to someone."] },
      { title: "Approve a hand-over", steps: ["When a job is handed to another section, check the findings, then approve or send it back."] },
      { title: "Review a procedure", steps: ["Procedure review in the menu: check it is right, then send it for publishing or ask a question."] },
    ],
    tips: ["You are told when someone takes a job, so you always know who is on what."],
  },
  section_engineering: {
    welcome: [
      "You see faults escalated to you first: the ones that persist or need a decision.",
      "Add your guidance on the fault; the person on the job is told.",
      "Below that, how your section is doing across the regions.",
    ],
    tasks: [
      { title: "Guide an escalated fault", steps: ["Open it from \"Needs you now\" or Escalations.", "Read what has been tried, then Add guidance."] },
      { title: "Read your section's trends", steps: ["Analytics: response and repair times, repeats, what is likely to fail."] },
    ],
    tips: ["Escalation reaches you only when it is needed: not working after the set hours, a safety report, or a repeat soon after a fix."],
  },
  maintenance_overview: {
    welcome: [
      "All sections at a glance: open faults, response and repair times, repeats.",
      "Every figure says how many faults it is based on.",
      "Reports in the menu give the weekly, monthly and yearly summary to print or email.",
    ],
    tasks: [
      { title: "See how maintenance is doing", steps: ["Analytics: pick the period and section.", "Likely to fail (under More): equipment that may fail soon, with the reasons."] },
      { title: "Name a knowledge owner", steps: ["Library → an equipment type → Owner: the person who keeps its knowledge current."] },
    ],
    tips: ["With fewer than five faults a figure says \"too few to compare\" instead of a misleading trend."],
  },
  om_overview: {
    welcome: ["How faults move from Operations through each section, and where they wait.", "Analytics and Reports hold the detail.", "Every figure says how many faults it is based on."],
    tasks: [{ title: "Find where work waits", steps: ["Home: the flow from report to confirmation.", "Analytics: response and repair times by section."] }],
    tips: [],
  },
  supervision: {
    welcome: ["Procedures checked by a Chief Technician wait for you to publish them.", "Once published, everyone finds them in the library.", "\"Needs you now\" shows how many are waiting."],
    tasks: [{ title: "Publish a procedure", steps: ["Procedure review: read it, including the failed attempts behind it.", "Publish, or send a question back."] }],
    tips: [],
  },
  executive: {
    welcome: ["Headline figures and trends only.", "Reports gives a printable summary for any period.", "No individual fault or person is shown here."],
    tasks: [{ title: "Read the headline", steps: ["Home and Analytics: faults, time to restore, repeats, compared with the previous period."] }],
    tips: [],
  },
  workforce: {
    welcome: ["Staff, roles and contribution evidence; no fault details.", "Recognition: points for verified knowledge contributions, and awards.", "Counting knowledge in appraisal is proposed, for management to approve."],
    tasks: [
      { title: "See where know-how is held by few", steps: ["Expert knowledge → Known by few: equipment only one or two people have fixed.", "Encourage them to share an expert session; their names stay on it and earn recognition."] },
      { title: "Award or redeem points", steps: ["Recognition: record an award, or redeem points for someone."] },
    ],
    tips: [],
  },
  administration: {
    welcome: [
      "Account requests come first: approve, correct or reject them.",
      "The Admin console has Health, Rules, the Equipment register and the Audit trail.",
      "You run the system; maintenance decisions stay with maintenance.",
    ],
    tasks: [
      { title: "Approve an account", steps: ["User management → Account requests: check the person, confirm their job, section and region, Approve."] },
      { title: "Check the system", steps: ["Admin console → Health: everything should say OK. Anything else is explained there."] },
      { title: "Change a rule", steps: ["Admin console → Rules: change the number, Save. It applies at once and is recorded in the Audit trail."] },
      { title: "Add demo equipment", steps: ["Admin console → Equipment register → Add equipment, or Import from a spreadsheet (Check first, then Import)."] },
    ],
    tips: ["The developer account also has View as (read-only), the banner, feature switches and Reset demo data."],
  },
};

GUIDES.supplies = {
  welcome: [
    "\"Waiting for you\" lists the parts you can act on: approved ones to order, and deliveries to record.",
    "Each step keeps its time, so everyone can see where a replacement is and how long it has waited.",
    "Makers and Suppliers show who serves KPC well, compared fairly and only with enough records.",
  ],
  tasks: [
    { title: "Order an approved part", steps: ["Waiting → the part → choose the supplier, the order reference and the date they promised.", "Record the order. The person who asked is told."] },
    { title: "Record a delivery", steps: ["Say what condition it arrived in.", "Damaged, wrong or not working? Send it back: it waits for delivery again and the return is counted against the supplier."] },
    { title: "Warranty", steps: ["After fitting, record whether a warranty claim was made, honoured or refused."] },
    { title: "Keep the register", steps: ["Register → add a maker, supplier or contractor. One company can be all three."] },
  ],
  tips: ["A part past its promised date shows in red.", "\"Time to replace\" shows which step takes the most days: the one to improve first."],
};

export function guideFor(home: string): Guide {
  return GUIDES[home] ?? FIELD;
}

/**
 * "Help for this page": on every screen, what it is for and how to use it in three steps or fewer.
 * Matched by the start of the address (the longest match wins).
 */
export type PageHelp = { title: string; purpose: string; steps: string[] };

export const PAGE_HELP: Record<string, PageHelp> = {
  "/dashboard": { title: "Your home page", purpose: "What needs you now, most urgent first, then your own work.",
    steps: ["Start at the top: each line has one button for the next thing to do.", "Safety items are always first.", "Nothing at the top? You are up to date."] },
  "/report": { title: "Report a fault", purpose: "Tell maintenance something is wrong, in a few taps.",
    steps: ["Find the equipment by tag or by describing it.", "Tap what is wrong and the effect; say if anyone or anything is at risk.", "Check who should come, then Submit report."] },
  "/faults": { title: "Find previous work", purpose: "Every fault and what was done about it: what worked and what didn't.",
    steps: ["Search by tag, words or reference.", "Open a fault: Now (the work), What we know (past fixes), History (every step).", "A failed attempt is useful too: it saves the next person time."] },
  "/equipment": { title: "Equipment", purpose: "One page per piece of equipment: open faults, its history, where it came from and the knowledge for its type.",
    steps: ["Search by tag or the name people use for it.", "Open it to see what has happened before and the usual causes.", "Report a fault on it from the same page."] },
  "/library": { title: "Library", purpose: "What worked and what didn't, organised by type of equipment and by problem.",
    steps: ["Pick the type of equipment.", "Pick the problem as Operations would describe it.", "Read the likely causes, what worked, and the approved procedures."] },
  "/knowledge": { title: "Procedures", purpose: "Every published procedure, with who wrote it and how often it worked.", steps: ["Search, open, follow. Each shows when it was last confirmed working."] },
  "/watch": { title: "Likely to fail", purpose: "Equipment that may fail soon, worked out from its own history, with the reasons.", steps: ["Read why each one is listed.", "Check it on your next visit; a temporary fix still in place is a common reason."] },
  "/expertise": { title: "Expert knowledge", purpose: "Know-how from experienced colleagues, shared so everyone can use it. Names stay on it.",
    steps: ["Known by few: equipment only one or two people have fixed.", "Expert sessions: a colleague writes while the expert talks.", "Ask the expert: a question per equipment type; the answer that solved it is kept."] },
  "/drawings": { title: "Drawing differences", purpose: "Where the installation no longer matches its drawing.", steps: ["Verify what was reported.", "Verified differences print on every job card until the drawing is updated."] },
  "/supplies": { title: "Parts & suppliers", purpose: "Every replacement from request to fitting, and how makers, suppliers and contractors are doing.",
    steps: ["Waiting: parts on their way. Those you can act on come first, with one form each.", "Time to replace: where the days go between a fault and the new part fitted.", "Makers and Suppliers: compared fairly, only like with like, and only with enough records."] },
  "/approvals": { title: "Procedure review", purpose: "Procedures waiting for your check before everyone can use them.", steps: ["Read it, including the failed attempts behind it.", "Approve, or ask a question back to the author."] },
  "/escalations": { title: "Escalations", purpose: "Faults brought to an engineer because they persist or need a decision.", steps: ["Read what has been tried.", "Add guidance: the person on the job is told at once."] },
  "/analytics": { title: "Analytics", purpose: "Trends: response and repair times, repeats, and where work waits.", steps: ["Pick the period and section.", "Every figure says how many faults are behind it."] },
  "/reports": { title: "Reports", purpose: "Weekly, monthly and yearly summaries to read, print or email.", steps: ["Pick the period.", "Print or choose to receive it by email."] },
  "/recognition": { title: "Points & awards", purpose: "Points for verified knowledge that helped colleagues, and the awards wall.", steps: ["Every point shows the work behind it.", "Speed and report counts never earn points."] },
  "/people": { title: "People", purpose: "Accounts, roles and access requests.", steps: ["Account requests come first.", "Check the person's job, section and region before approving."] },
  "/admin": { title: "Admin console", purpose: "Health, rules, the equipment register and the audit trail.", steps: ["Health should say OK everywhere.", "Every rule change is recorded in the audit trail."] },
  "/sync": { title: "Sync", purpose: "Work saved on this device while there was no connection.", steps: ["It is sent by itself when the connection is back.", "A conflict means someone else changed it meanwhile: choose which to keep."] },
  "/account": { title: "My account", purpose: "Your details, password and display.", steps: ["Change your password or the text size here."] },
  "/jobs": { title: "Job", purpose: "The job card to print and take, the write-up after the visit, and turning a fix into a procedure.",
    steps: ["Print the job card before you go (no phone needed at the equipment).", "Back at your desk, write up what you found and each thing you tried.", "It's working again puts it back in service at once."] },
};

export function pageHelp(pathname: string): PageHelp | null {
  const key = Object.keys(PAGE_HELP).filter((path) => pathname === path || pathname.startsWith(`${path}/`)).sort((a, b) => b.length - a.length)[0];
  return key ? PAGE_HELP[key] : pathname === "/" ? PAGE_HELP["/dashboard"] : null;
}

/** The words behind the "?" hints. */
export const TERMS: Record<string, string> = {
  "needs-you": "One list of what is waiting for you, most urgent first: safety, then what is holding someone else up, then your own work. Each line has one button.",
  "likely-to-fail": "Equipment that may fail soon, worked out from its own history: repeats, temporary fixes still in place, and how long since the last failure. Each one says why it is listed.",
  escalation: "When a fault is brought to an engineer: to the regional Senior Engineer if it is not working again after the set hours, is a safety report, or the Chief Technician asks; to the section Chief Engineer if it keeps coming back or needs spares, a design change or a contractor.",
  "write-up-check": "After a fix, the Chief Technician reads the write-up: is what was found and tried clear enough for the next person? It never holds up the repair; the equipment is already working again.",
  sync: "Work saved on this device while there was no connection. It is sent by itself when the connection is back. \"Conflicts\" are changes someone else made meanwhile: you choose which to keep.",
  "open-pickup": "Anyone free can take a new job, from any section. The first to take it gets it, and their Chief Technician is told.",
  library: "What worked and what didn't, organised by type of equipment and by problem, with the procedures that came out of real fixes.",
};
