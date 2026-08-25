# OBU telemetry — engineering exercise

There is a fleet of roughly 3000 city buses that is running for daily commute. Every bus carries a small device called OBU (on-board unit)
that transmits data in using the **JT/T 808** protocol, over a plain TCP
connection to a back-end server.

The directory `data/` contains actual data from real buses on two days.
Your job is to build the first slice of the platform that turns those bytes into
something an operations person can actually look at.

---

## Time budget

**3 days.** 

Submit what you have in 3 days with a `NOTES.md` saying what you would do
next. An honest partial submission scores higher than a padded complete one, and
we would much rather see three things done properly than seven done loosely.

Use any language, database and charting library you like. The only requirement is
that we can run it from your README on a clean machine.

---

## The data

```
data/
  day1/capture-14.log     one device, one hour
  day2/capture-13.log     several devices
  day2/capture-14.log     several devices, the busy hour
```

The format is what the collecting server wrote:

```
04-Aug-2026 13:02:11: 203.0.113.14:43902-
7E020000680088000000010016000000100004...127E
```

A line with a timestamp and a `host:port-` suffix, then the frame it received on
the following line, as hex. Lines like `Monitor success` are the collector's own
logs and can be ignored. 

Device identifiers, IP addresses, SIM ICCIDs and number plates have been replaced
with consistent pseudonyms. Nothing else has been touched: the timing, the frame
contents, the ordering and every anomaly are exactly as captured.

`PROTOCOL.md` in this repo is the protocol reference. Read its "Known gaps"
section before you start.

---

## Part 1 — Parse

Write a parser that reads the logs and decodes the frames.

- Frames are delimited by `0x7E`. Decode the header — message ID, body
  properties, device identifier, serial number — and the body.
- **Verify the check code.** Report frames that fail it. Do not silently drop
  them and do not silently accept them.
- Decode the bodies of at least `0x0200` (location), `0x0002` (heartbeat),
  `0x0100` (registration) and `0x0102` (authentication).
- For `0x0200`: decode the alarm and status words into named flags, latitude and
  longitude into decimal degrees, speed, heading, altitude and the timestamp. The
  fixed part of the body is followed by **variable-length extension items**. Split
  each one into its id, length and value. Decode the values for the ids that
  `PROTOCOL.md` documents, and keep the rest as raw bytes rather than discarding
  them.
- Some frames in this capture are **not in the specification**, and some are not
  JT/T 808 at all. Do not crash. 
  
At the end of a run your parser should be able to tell us, for the whole dataset:
how many frames it saw, how many it decoded, how many failed the check code, and
how many bytes it could not account for. **Every byte should be either decoded or
explicitly reported as undecoded.**

## Part 2 — Store

Design a basic schema and load the parsed data into a database of your choice.

Constraints it has to survive:

- **The same record arrives many times.** Running your ingest twice, or over
  overlapping files, must not produce duplicate rows. Pick a de-duplication key
  and defend it. Arrival time and message serial number are both traps — work out
  why before you use either.
- **More than one device can report the same timestamp.** Device identity has to
  be part of any key.
- **A zero is not always a measurement.** Several fields here are always zero.
  Decide how your schema distinguishes "measured as zero" from "never measured",
  and make sure the distinction survives into Part 3.
- **Volume.** One bus produces roughly what you see here. Multiply by 3300 buses
  and 365 days, and say in `NOTES.md` what that means for your storage choice.

## Part 3 — Render

A small web page or dashboard, served by your own code, showing at least:

- A **time series** of a field that actually varies over the capture window. Find
  one — not every field does.
- A **per-device summary**: frames received, check-code failures, duplicates
  suppressed, first and last seen, and the message-type breakdown.

Screenshots are not a submission. It has to run.

---

## What to submit

A git repository containing:

- **The code**, with a `README.md` giving one command to set up, one to ingest and
  one to serve. Assume we have Docker and nothing else installed.
- **`NOTES.md`**, covering:
  - your schema, and why;
  - your de-duplication key, and why;
  - what you did not do, and why;
  - where your design breaks at 3300 buses.
- **Tests.** At minimum: the frame-level transport handling, check-code
  verification, and one complete frame decoded to expected values.

Keep the commit history. We would rather see the real one than a single squashed
commit.

## Ground rules

- **AI assistants are allowed and expected.**  But you should understand what you did. Be ready to explain
  any line of what you submit — we will pick some and ask.
- **If the specification and the data disagree, the data wins.** Say so in
  `NOTES.md` when it happens.
- **Do not fabricate.** If you could not decode something, write that down. "I
  looked for X and it is not there" is worth more to us than a confident guess,
  and we score it that way.
- Questions are welcome. Send them; asking a good one is a positive signal, not a
  negative one.
