# Parts and suppliers (procurement)

Illustrative prototype. No maker, supplier or contractor in the demonstration data is a real company, and no purchasing system is connected. Orders are recorded by hand; a link to SAP waits for board approval and ICT authorisation.

## The three questions it answers

1. **How long from fault to the new part fitted, and where do the days go?**
2. **Which makers' equipment lasts?**
3. **Which suppliers and contractors serve us well?**

Each answer comes from the records, never from opinion. Every figure says how many records are behind it, and with too few it says so instead of ranking anyone.

## One replacement, step by step

```
Fault ──► Asked for ──► Approved ──► Ordered ──► Delivered ──► Fitted
          technician    CT / SE /    Procurement  Procurement   technician
          (fault page)  CE / MM      (supplier,   (condition;   (or a
                                     promised     send back if  contractor)
                                     date, PO)    not right)
```

- **Asked for:** from the fault page ("Parts for this job") or the equipment page. A Chief Technician, Senior Engineer, Chief Engineer or the Maintenance Manager asking for their own section's part approves it at once.
- **Approved:** by the section's Chief Technician (also SE, CE, MM). They are told when a part is asked for.
- **Ordered:** by the Procurement Officer (or the Maintenance Manager): supplier, maker if known, order reference, the date the supplier promised, warranty months and cost.
- **Delivered:** the condition is recorded. If it arrived damaged, wrong or not working it can be **sent back**: it waits for delivery again and the return counts against the supplier. The person on the job is told it is ready to fit.
- **Fitted:** by KPC staff or a contractor. A **whole unit** also changes the equipment's maker, supplier, fitter, in-service date and warranty, so from then on the new unit is the one being judged.
- **Not needed:** the person who asked, an approver or procurement can cancel it, with a reason.
- **Warranty:** after fitting, procurement records a claim as made, honoured or refused.

Each step keeps its own time and who did it ("Every step" on each card). People are told when it is their turn, through the bell.

## Where the days go

For fitted replacements of the last 12 months that came from a fault, the median days at each step:

| Step | From → to |
|---|---|
| Fault to request | the fault was reported → a part was asked for |
| Approval | asked for → approved |
| Ordering | approved → ordered |
| Delivery | ordered → delivered |
| Fitting | delivered → fitted |

The page names the step that takes the most days: the one to improve first. Medians are used so that one very late order does not hide the usual picture. The clock stops when the part is fitted; the equipment may have been working earlier on a temporary fix, which the fault's own restoration time already shows.

On **Waiting**, a part is shown in red when it has waited much longer than that step usually takes, or is past the supplier's promised date.

## Makers: compared fairly

- **Like with like.** A maker is compared only with other makers of the **same type** of equipment (pumps with pumps, never pumps with transmitters).
- **Per year of service.** Failures per unit-year over the last 3 years, from the date each unit was fitted. A maker with many units is not penalised for having many.
- **Only failures that are the equipment's own doing count.** Counted: a part failed, wear or end of life, mechanical damage, a leak or seal failure. Not counted: wrong settings, loose connections, power, communications, dirt and operating errors. These are shown as "not counted", and failures with no cause recorded yet are shown separately.
- **Not by chance.** If makers did not differ, each failure would fall on a maker in proportion to its years of service. A maker is called **better** or **worse** only when the actual split would happen by chance less than 1 time in 20, with at least 3 failures and 3 unit-years behind it. Otherwise it says "No clear difference yet".
- **Early failures** (within a year of fitting) and **failures under warranty** (which could have been claimed) are shown for each maker.
- Types with only one maker recorded are listed in a table: nothing to compare with yet.

## Suppliers and contractors

| Supplier | What it means |
|---|---|
| Usual delivery | median days from order to arrival |
| On time | delivered by the date they promised (only orders with a promised date) |
| Arrived with a problem | damaged, wrong or not working, including those sent back |
| Failed soon after fitting | the part they supplied failed within 90 days from a cause in the equipment itself |
| Warranty claims | honoured or refused |
| Late now | ordered, still not delivered, past the promised date |

For contractors: equipment they fitted that had a fault within 30 days (operating errors not counted), and the usual time from delivery to fitting.

A supplier or contractor is judged only with at least 3 records; below that it says "too few to judge".

## Where it came from

Each equipment page has **Where it came from**: maker and model, supplier, who fitted it, in service since, and warranty (with a warning while it is still under warranty, so a failure is claimed). The Procurement Officer, the Maintenance Manager, the System Administrator and the section's Chief Technician can edit it.

## Who does what

| | See | Ask for | Approve | Order, deliver, warranty | Fit | Register, where it came from |
|---|---|---|---|---|---|---|
| ST, PT, AE, E, Systems Automation | own section | yes | | | yes | |
| CT | own section | yes | own section | | yes | where it came from (own section) |
| SE, CE | own section | yes | own section | | yes | |
| Procurement Officer | all | | | yes | | yes |
| Maintenance Manager | all | yes | yes | yes | | yes |
| GM, Supervisor | all | | | | | |
| System Administrator | all | | | | | yes |
| HR, CEO, Operations | | | | | | |

The **Procurement Officer** is a new role (level PROC). Their home page is Parts and suppliers. Demonstration account: `demo.procurement@kpc.co.ke`.

## API

| Endpoint | What |
|---|---|
| `GET /api/v1/procurement/overview` | Open replacements (those you can act on first), recently finished, counts by step, where the days go |
| `GET /api/v1/procurement/scorecards` | Makers, suppliers, contractors, with the rules |
| `GET /api/v1/procurement/companies` | The register, plus the delivery conditions and warranty claim options |
| `POST /api/v1/procurement/companies`, `PATCH …/{id}` | Add or change a company (`name`, `kinds`: MANUFACTURER, VENDOR, CONTRACTOR) |
| `GET /api/v1/procurement/replacements?fault_id=` or `?equipment_id=` | Replacements for one fault or one piece of equipment |
| `POST /api/v1/procurement/replacements` | Ask for a part: `fault_id` or `equipment_id`, `item`, `part_number`, `quantity`, `whole_unit`, `reason` |
| `POST …/{id}/approve`, `/cancel`, `/order`, `/deliver`, `/fit`, `/warranty` | Each step |
| `GET`, `PUT /api/v1/procurement/equipment/{id}` | Where it came from |

Tables: `companies`, `replacements`; on `equipment`: `manufacturer_id`, `supplier_id`, `installer_id`, `installed_on`, `warranty_until` (migration 0017).

## Later, with approval

- Orders, deliveries and suppliers from SAP instead of by hand.
- Stores: what is already in stock before ordering.
- Cost per unit-year by maker (purchase plus repair), once costs are recorded consistently.
