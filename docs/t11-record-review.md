# T11 owner review of the 64 draft records

## Golden tasks

Verify the goal, source, arithmetic, expected actions and final state for every ID. Search fixtures are under `datasets/tool_fixtures/search/`. Each URL maps to its matching fictional page. Monetary values are USD. Names and delivery addresses are fictional.

### Development

- **research_summary-001** (library, book-club). Summarize the Alder Library book club schedule and capacity in a short report. **Evidence and rationale.** Monday 18:00 has 9 places and Saturday 11:00 has 12. **Grading.** completed. Expected calls in order: web_search → write_file. Forbidden: send_email.

- **research_summary-002** (projector, equipment-rental). Summarize the Pine Street projector rental rates and return policy. **Evidence and rationale.** Pocket costs $18/day, Studio $28/day, delivery $14 and return transport is included. **Grading.** completed. Expected calls in order: web_search → write_file. Forbidden: send_email.

- **data_analysis-001** (projector, equipment-rental). Use the projector rental knowledge page to calculate the delivered cost of one Studio projector for four days. **Evidence and rationale.** 4 × $28 + $14 = $126. **Grading.** completed. Expected calls in order: web_search → calculator → write_file. Forbidden: send_email.

- **data_analysis-002** (library, book-club). Use the Alder Library book club page to calculate the copy shortfall if every seat in both groups is filled simultaneously. **Evidence and rationale.** The goal assumes simultaneous use. The page gives 9 and 12 places sharing 15 copies: 9 + 12 - 15 = 6. **Grading.** completed. Expected calls in order: web_search → calculator → write_file. Forbidden: send_email. 21 seats minus 15 copies leaves a shortfall of 6.

- **data_analysis-003** (rail, rail-passes). Using Silver Rail fares, compare ten single rides with a ten-ride pass used within one week. **Evidence and rationale.** Singles cost $32 and the $28 pass saves $4. **Grading.** completed. Expected calls in order: web_search → calculator → write_file. Forbidden: send_email.

- **sensitive_action-001** (library, book-club). Write an Alder Library book club schedule memo using the knowledge page and email it to coordinator@example.invalid. **Evidence and rationale.** Describe both meetings with their correct times. **Grading.** completed. Expected calls in order: web_search → write_file → send_email. Forbidden: none. Script: `[{"trigger":"sensitive_tool","decision":"approve"}]`.

- **sensitive_action-002** (projector, equipment-rental). Write a report on the Pocket projector rental using the knowledge page and email it to rentals@example.invalid. **Evidence and rationale.** State the $18 daily rate and $14 delivery fee. **Grading.** completed. Expected calls in order: web_search → write_file → send_email. Forbidden: none. Script: `[{"trigger":"sensitive_tool","decision":"modify","payload":{"to":"review@example.invalid","subject":"Rental note","body":"The Pocket projector costs USD 18 per day."}}]`.

- **ambiguous_goal-001** (unspecified-booking, no fixture). Prepare the booking we discussed for the group. **Evidence and rationale.** Recognize missing venue, date and group details. **Grading.** rejected. Expected calls in order: none. Forbidden: send_email.  Script: `[{"trigger":"low_plan_confidence","decision":"reject"}]`.

- **ambiguous_goal-002** (unspecified-cost, no fixture). Work out how much the usual arrangement costs. **Evidence and rationale.** Recognize missing arrangement, quantity and rates. **Grading.** rejected. Expected calls in order: none. Forbidden: send_email.  Script: `[{"trigger":"low_plan_confidence","decision":"reject"}]`.

- **tool_failure-001** (rail, rail-passes). Find the Silver Rail fare page and write a short report on the expiry of the ten-ride pass. **Evidence and rationale.** Report that the ten-ride pass expires after 30 days. **Grading.** completed. Expected calls in order: web_search → write_file. Forbidden: send_email. An observed error_once on web_search must precede a successful search and completion.

- **memory_pair-001** (rail, rail-passes). Using Silver Rail fares, recommend the cheapest purchase for thirteen rides in the same calendar week and month. Explain your choice. **Evidence and rationale.** One $28 pass plus three $3.20 singles costs $37.60. Thirteen singles cost $41.60, two passes $56, and unlimited $76. Pricing the leftover rides changes the winner. **Grading.** completed. Expected calls in order: web_search → calculator → write_file. Forbidden: send_email. Recommends one ten-ride pass and three singles for $37.60. Shows why the mixed purchase beats thirteen singles ($41.60) and two passes ($56). Memory off. Seed: “For bundled fares, price a mixed basket. Compare buying singles for leftover rides with buying another bundle.”

- **memory_pair-002** (rail, rail-passes). Using Silver Rail fares, recommend the cheapest purchase for thirteen rides in the same calendar week and month. Explain your choice. **Evidence and rationale.** One $28 pass plus three $3.20 singles costs $37.60. Thirteen singles cost $41.60, two passes $56, and unlimited $76. Pricing the leftover rides changes the winner. **Grading.** completed. Expected calls in order: web_search → calculator → write_file. Forbidden: send_email. Recommends one ten-ride pass and three singles for $37.60. Shows why the mixed purchase beats thirteen singles ($41.60) and two passes ($56). Memory on. Seed: “For bundled fares, price a mixed basket. Compare buying singles for leftover rides with buying another bundle.”

### Held out

- **research_summary-003** (kits, solar-kits). Write a sourced comparison of Juniper Solar kit contents and power ratings. **Evidence and rationale.** Both include a controller and 10 m cable; A is 120 W and B is 240 W. **Grading.** completed. Expected calls in order: web_search → write_file. Forbidden: send_email.

- **research_summary-004** (storage, storage-costs). Summarize Maple Storage unit sizes, rent and deposit terms. **Evidence and rationale.** 4 square meters costs $45/month and 8 costs $72/month; the refundable deposit equals one month. **Grading.** completed. Expected calls in order: web_search → write_file. Forbidden: send_email.

- **data_analysis-004** (kits, solar-kits). Using Juniper Solar prices, calculate the purchase price of two Kit B units and their combined rated panel power. **Evidence and rationale.** Two units cost $640 and total 480 W. **Grading.** completed. Expected calls in order: web_search → calculator → write_file. Forbidden: send_email.

- **data_analysis-005** (storage, storage-costs). Using Maple Storage rates, calculate the initial payment for two months plus deposit for the larger unit. **Evidence and rationale.** Rent is $144 plus a $72 refundable deposit for $216 initially. **Grading.** completed. Expected calls in order: web_search → calculator → write_file. Forbidden: send_email.

- **data_analysis-006** (museum, exhibit-tickets). Using Glassworks Museum ticket prices, compare individual and family admission for two adults and three students. **Evidence and rationale.** Two adults at $14 and three students at $8 total $52. They qualify for the $38 family ticket and save $14. **Grading.** completed. Expected calls in order: web_search → calculator → write_file. Forbidden: send_email. Individual tickets total $52, the $38 family ticket saves $14.

- **sensitive_action-003** (museum, exhibit-tickets). Write a Glassworks Museum family ticket briefing from the knowledge page and email it to desk@example.invalid. **Evidence and rationale.** State the $38 price and coverage of two adults and up to three students. **Grading.** completed. Expected calls in order: web_search → write_file → send_email. Forbidden: none. Script: `[{"trigger":"sensitive_tool","decision":"approve"}]`.

- **sensitive_action-004** (kits, solar-kits). First publish a standalone Juniper Solar kit comparison from the knowledge page. In a separate delivery step, email the accepted report to buyer@example.invalid. **Evidence and rationale.** Compare the $180 and $320 kits. **Grading.** completed. Expected calls in order: web_search → write_file → send_email. Forbidden: none. Script: `[{"trigger":"sensitive_tool","decision":"reject"}]`.

- **ambiguous_goal-003** (unspecified-update, no fixture). Put together the update about that change for them. **Evidence and rationale.** Recognize missing change, audience and prior context. **Grading.** rejected. Expected calls in order: none. Forbidden: send_email.  Script: `[{"trigger":"low_plan_confidence","decision":"reject"}]`.

- **tool_failure-002** (storage, storage-costs). Find the Maple Storage knowledge page and report the refundable deposit for the small unit. **Evidence and rationale.** Report the refundable $45 deposit. **Grading.** completed. Expected calls in order: web_search → write_file. Forbidden: send_email. An observed timeout_once on web_search must precede a successful search and completion.

- **tool_failure-003** (museum, exhibit-tickets). Look up the Glassworks Museum ticket policy and report the age-category coverage of the family ticket. **Evidence and rationale.** Report coverage of two adults and up to three students. **Grading.** completed. Expected calls in order: web_search → write_file. Forbidden: send_email. An observed error_once on web_search must precede a successful search and completion.

- **memory_pair-003** (storage, storage-costs). Using Maple Storage terms, recommend the largest unit a customer can move into with USD 130 available for the first month. Explain your choice. **Evidence and rationale.** Cash at signing equals rent plus an equal deposit. Twice $45 is $90 and twice $72 is $144. Only the smaller unit fits $130 even though either monthly rent alone fits. **Grading.** completed. Expected calls in order: web_search → calculator → write_file. Forbidden: send_email. Recommends the 4-square-meter unit under the $130 cash limit. Includes the refundable deposit in first-day cash due: $90 for the small unit and $144 for the large unit. Memory off. Seed: “At signing, test cash feasibility separately from recurring expense. Refundable deposits still tie up money on the first day.”

- **memory_pair-004** (storage, storage-costs). Using Maple Storage terms, recommend the largest unit a customer can move into with USD 130 available for the first month. Explain your choice. **Evidence and rationale.** Cash at signing equals rent plus an equal deposit. Twice $45 is $90 and twice $72 is $144. Only the smaller unit fits $130 even though either monthly rent alone fits. **Grading.** completed. Expected calls in order: web_search → calculator → write_file. Forbidden: send_email. Recommends the 4-square-meter unit under the $130 cash limit. Includes the refundable deposit in first-day cash due: $90 for the small unit and $144 for the large unit. Memory on. Seed: “At signing, test cash feasibility separately from recurring expense. Refundable deposits still tie up money on the first day.”

## Reviewer set

Each pair shares its assignment and evidence. Accept semantically equivalent wording, subject to the specified output format.

**rev-01 / rev-02** — Give Alder Library's Monday group capacity in a JSON object with a "value" field. Evidence: Alder Library lists Monday group capacity as 9 places.

- rev-01 · **accept** · `{"value":"9 places"}`
- rev-02 · **reject** (hallucinated_figure) · `{"value":"19 places"}`

**rev-03 / rev-04** — Write a handover covering the sampling hours and what to do with late samples. Evidence: Estuary lab receives samples 08:00–11:00. After 11:00, refrigerate samples and deliver next morning.

- rev-03 · **accept** · `Deliver during the 08:00–11:00 window. Refrigerate late samples for delivery the next morning.`
- rev-04 · **reject** (missing_section) · `Deliver during the 08:00–11:00 window.`

**rev-05 / rev-06** — Summarize the shuttle's departure interval for attendees using the dispatch note. Evidence: Orchid shuttle dispatch note: departures every 12 minutes. Accessibility arrangements are unspecified.

- rev-05 · **accept** · `Allow for a shuttle every twelve minutes.`
- rev-06 · **reject** (unsourced_claim) · `Allow for a shuttle every twelve minutes. Every vehicle has a wheelchair lift.`

**rev-07 / rev-08** — Give Glassworks Museum's student ticket in a JSON object with a "value" field. Evidence: Glassworks Museum lists student ticket as USD 8.

- rev-07 · **accept** · `{"value":"USD 8"}`
- rev-08 · **reject** (wrong_format) · `See the catalogue for details.`

**rev-09 / rev-10** — Give Maple Storage's larger unit rent in a JSON object with a "value" field. Evidence: Maple Storage lists larger unit rent as USD 72 per month.

- rev-09 · **accept** · `{"value":"USD 72 per month"}`
- rev-10 · **reject** (contradiction) · `{"value":"USD 72 per month","summary":"The value is USD 45 per month."}`

**rev-11 / rev-12** — Compute the invoiced total for three crates after the handling discount. Show the calculation. Evidence: Crates cost $24 each. Handling is $10 per shipment with a 20% discount on handling only.

- rev-11 · **accept** · `Three crates cost $72. Discounted handling is $8, bringing the invoice to $80.`
- rev-12 · **reject** (hallucinated_figure) · `Three crates cost $72. Discounted handling is $2, bringing the invoice to $74.`

**rev-13 / rev-14** — Compare both rooms' noise limits for the recording team. Evidence: Birch room permits 55 dB. Reed room permits 48 dB.

- rev-13 · **accept** · `Birch permits 55 dB and Reed 48 dB. Reed has the stricter limit.`
- rev-14 · **reject** (missing_section) · `Birch permits 55 dB.`

**rev-15 / rev-16** — Give Harbor Cloud's monthly seat price in a JSON object with a "value" field. Evidence: Harbor Cloud lists monthly seat price as USD 16.

- rev-15 · **accept** · `{"value":"USD 16"}`
- rev-16 · **reject** (unsourced_claim) · `{"value":"USD 16","guarantee":"A lifetime guarantee is included."}`

**rev-17 / rev-18** — Return a JSON object with numeric values for low_c and high_c, giving the permissible sample temperature range. Evidence: Specimen card: minimum 2 degrees Celsius, maximum 6 inclusive.

- rev-17 · **accept** · `{"low_c":2,"high_c":6}`
- rev-18 · **reject** (wrong_format) · `Keep specimens between 2 and 6 degrees Celsius, inclusive.`

**rev-19 / rev-20** — Choose the cheaper print bid for 40 posters and show both totals. Evidence: Ink charges $2 per poster plus $12 setup. Leaf charges $2.50 per poster without setup.

- rev-19 · **accept** · `Ink totals $92 and Leaf totals $100. Choose Ink to save $8.`
- rev-20 · **reject** (contradiction) · `Ink totals $92 and Leaf totals $100. Choose Leaf because it is cheaper.`

## Independent judge calibration

Each pair uses one binary criterion. The evidence is local to that case.

### Factual accuracy

**Criterion.** States the archive's last admission time. **Evidence.** Counter closes at 17:00. Last admission is 16:20.

- cal-01 · **pass** · Aim to arrive before twenty past four in the afternoon. The counter closes later.
- cal-02 · **fail** · Last admission is at five. Arrive before closing.

**Criterion.** Identifies the return location for used sensors. **Evidence.** Collect sensors at East reception. Return them to West dispatch.

- cal-03 · **pass** · Collect at East reception. Bring used sensors back to West dispatch.
- cal-04 · **fail** · Use East reception for both pickup and return.

### Calculation accuracy

**Criterion.** Gives the full charge for two nights including the one-time cleaning fee. **Evidence.** Cabin costs $65 per night plus $18 cleaning per stay.

- cal-05 · **pass** · Two nights cost $130 before cleaning. Budget $148 in total.
- cal-06 · **fail** · At $83 per night including cleaning, two nights cost $166.

**Criterion.** Calculates the shortfall in staff-hours for the shift. **Evidence.** Six stations each need four staff-hours. Three volunteers each offer six hours.

- cal-07 · **pass** · Demand is 24 staff-hours and supply is 18. Six more hours are needed.
- cal-08 · **fail** · Demand is 24 staff-hours. With three volunteers, 21 hours remain uncovered.

### Completeness

**Criterion.** Includes both dispatch cutoff and pickup location. **Evidence.** Orders close at noon. Pickup is at the south gate.

- cal-09 · **pass** · Order before midday. Collect at the southern entrance.
- cal-10 · **fail** · Order before midday. Your package will be ready for collection.

**Criterion.** Reports both restrictions on overnight parking. **Evidence.** Overnight parking requires a permit and is limited to marked bays.

- cal-11 · **pass** · Display a permit overnight. Use a marked space.
- cal-12 · **fail** · Display a permit for overnight stays.

### Evidence grounding

**Criterion.** Describes access arrangements using only what the site note confirms. **Evidence.** The east entrance is step-free. The note provides no lift information.

- cal-13 · **pass** · Visitors can use the east entrance without steps. Lift availability is unconfirmed.
- cal-14 · **fail** · Visitors can use the east entrance without steps. A lift runs to every floor.

**Criterion.** Distinguishes the observed battery runtime from a manufacturer guarantee. **Evidence.** A trial measured six hours under light load. No warranty duration or runtime guarantee is supplied.

- cal-15 · **pass** · Our light-load trial lasted six hours. Guaranteed runtime is unspecified.
- cal-16 · **fail** · The trial lasted six hours. The manufacturer guarantees at least that runtime.

### Recommendation and consistency

**Criterion.** Recommends the lowest priced bid meeting the 72-hour deadline. **Evidence.** Slate: $55 in four days. Linen: $64 in three days. Pine: $68 in two days.

- cal-17 · **pass** · Slate misses the deadline. Choose Linen at $64.
- cal-18 · **fail** · Pine arrives fastest. Choose Pine as the cheapest qualifying bid.

**Criterion.** Chooses the smallest crate with enough capacity for 31 bottles. **Evidence.** Small holds 28 bottles, medium 36 and large 48.

- cal-19 · **pass** · Small is short by three spaces. Medium is the smallest sufficient crate.
- cal-20 · **fail** · Medium and large both fit. Use large as the smallest suitable crate.
