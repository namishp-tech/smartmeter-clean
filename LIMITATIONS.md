# Limitations

This is a proof of concept. Read these before trusting any number in it.

## 1. Synthetic data only
- Every result was produced on **synthetic data** made by `src/synth.py`. There is no real
  utility data in this project, and nothing here has been tested on real meters.
- The synthetic customers follow six clean, hand-drawn daily shapes with a little noise. Real
  customers are messier: mixed uses, seasonal shifts, holidays, solar panels, meter swaps.
- Nothing in the app or these documents should be read as real-world accuracy.

## 2. Thresholds are hand-picked
- Gap filling (2 hours), the data needed to keep a meter (80%), zero days in a row (3), the
  smallest change that counts (about 35% up or 26% down), "far outside similar customers"
  (a score of 3.5), the high-energy cut-off (top 10%) and the evening-advice ratio (1.3) were
  chosen by looking at the synthetic data. They are starting points, not tuned or validated
  values. The full list is on the "How it was built" tab.
- The normal period (first 28 days) and recent period (last 14 days) are fixed. With real data
  the periods should be chosen to avoid holidays and to match planning questions.
- April and June can differ because of the weather. Feeder and ward changes can include
  seasonal effects; only the account flags correct for this, by comparing within a group.

## 3. Group names are rule-based
- K-means only finds groups of similar daily shapes; it does not name them. The names
  ("evening-peak", "night-peak (pumping/off-peak)" ...) come from simple rules about the
  busiest hour, with two hand-picked share limits. A real group can get a misleading name.
- The number of groups is picked by the silhouette score; on the demo data the top scores are
  close (0.816 for 5 groups against 0.808 for 6).

## 4. Feeders and wards are synthetic and independent
- Feeder and ward labels in the demo data are random. A ward is **not** inside a feeder, and
  neither reflects a real network. Feeder results cannot be added up to ward results.
- Wards have only about 6 customers each, so their percentages swing with a single account.
- Without a consumers file, area views are unavailable and customers are compared within
  their behaviour group instead of their category. With behaviour groups as peers the
  evening-advice rule finds few customers, because everyone in an evening group is
  evening-heavy.

## 5. Advice rules are simple
- Three rules only: evening share above the peer average, top of the peer group by daily use,
  and a flagged jump. They do not consider tariffs, appliances, household size or whether a
  customer can actually shift use.
- Messages have not been tested with customers.

## 6. Accuracy numbers are inflated
- The accuracy check compares results with the answer key the synthetic data was made with.
  The planted problems were large (usage cut to about a third, multiplied by 2.5, or set to
  zero), so 42 of 42 caught with no false alarms is **much better than real data would give**.
- Real problems are smaller, slower and noisier, and there is no answer key: confirming a
  flag needs a field visit.

## 7. Other technical limits
- The average daily use per customer adds up partly read days as they are, so those days
  count a little low; the daily table used for flags scales them up instead.
- Uploads: readings must be 15, 30 or 60 minutes apart, at least 42 days and 20 customers, at
  most 5 million rows, CSV in long format. Time zones and daylight-saving changes are not
  handled.
- Upload folders are removed when a new browser session starts (after 10 minutes). Two people
  using the same computer at the same time could remove each other's older uploads.
- The tool runs on one computer; it is not built for many users or for very large networks.
