---
title: One Team, One Schedule
theme: silicon
tag: Silicon · Leadership
summary: Hardware, firmware and system software ship faster as one team with one schedule. How to break the habit of throwing work over the wall.
---

Most chip companies draw their organisation chart the same way. There is a hardware group, a firmware group, a software group, a test group and perhaps a board group. Each has its own manager, its own tools, its own tracker and its own schedule. On paper it looks tidy.

In practice, I have seen the same pattern play out in many places. Hardware finishes its part and hands it to firmware. Firmware finds that something does not quite work as expected and sends it back. Software waits for firmware. Test waits for everyone. Each group is busy and each group believes it is on time, and yet the product is late.

This is the "throw it over the wall" habit. It is not caused by bad engineers. It is caused by a structure that rewards each team for finishing its own piece rather than for shipping the whole. My strong belief, after many years leading chip, system and software work together, is that the fix is to run them as one team with one schedule.

## Why the wall exists

It helps to understand why the wall forms, because the causes are reasonable.

Chip design has hard, expensive milestones. Tape-out cannot easily move, so hardware schedules get the most attention. Software is seen as flexible because it can be changed later, so it gets scheduled after silicon. Different disciplines use different tools and vocabularies, which makes close collaboration feel slow. And performance reviews tend to measure what each group delivered, not what the product achieved.

Each of these makes sense on its own. Together they create a sequence where the most important integration learning happens last, when changes are most expensive.

## What one schedule means

One schedule does not mean everyone works on the same task. It means every team plans against the same product milestones, and those milestones are defined by what works end to end, not by what one group has finished.

For example, instead of "RTL freeze" and "driver complete" as separate goals in separate plans, a shared milestone might be "the boot path runs on the FPGA prototype with production boot code, and the first SDK example runs on it". That milestone cannot be met by any single group. It forces hardware, firmware and software to integrate early and often.

A good product schedule has a handful of these integrated milestones, each one a demonstrable step: a prototype that boots, a model that runs end to end, a board that a field engineer can use, a release a customer can install. Progress is measured by these, and everyone can see them.

## Practices that break the wall

Over the years I have found a few practices that make the biggest difference.

**Start from a shared platform.** An FPGA prototype or a good emulation model, available early, is the single most powerful tool for joining hardware and software. Firmware engineers can boot real code, software engineers can build the SDK on it, and hardware engineers get real usage instead of only their own tests. It also gives everyone the same reference when something looks wrong.

**Write the hardware-software interface together.** The register map, the interrupt scheme, the boot flow and the power states are where hardware and software meet. When these are written by one side and reviewed by the other at the end, problems hide in the gap. When they are written jointly, with a single machine-readable source that generates both RTL headers and software headers, a whole class of mismatches disappears.

**Share tests across the boundary.** A test written for pre-silicon verification should be reusable in post-silicon validation, and the same scenario should be expressible as a firmware test. When the same intent runs in simulation, on the prototype and on silicon, differences become signals instead of arguments.

**Put engineers in each other's reviews.** A firmware engineer in a hardware design review will ask how a feature is configured, how errors are reported and how it behaves after reset. A hardware engineer in a software review will spot assumptions the silicon cannot support. These questions are cheap early and costly late.

**Use one tracker and one release rhythm.** When a bug can move between hardware, firmware and software without changing systems, it gets fixed faster. A regular integrated release, even an internal one, keeps everyone honest about what really works together.

**Make integration somebody's job.** Integration does not happen by itself. A system architect or integration lead who owns the end-to-end flow, and who has the standing to ask any team for help, is worth far more than the headcount suggests.

## The leadership part

Structure and tools help, but the wall is ultimately cultural. Leaders build it or break it through what they reward.

If the only praise goes to the team that hit its own date, people will protect their date. If leaders celebrate the moment a model first ran end to end on real hardware, and credit everyone who contributed, people learn that integration is the goal.

How failures are discussed matters just as much. When an integration issue appears, the useful questions are "what did we learn about the interface?" and "how do we catch this earlier next time?" If the question is "whose fault is it?", people will spend their energy defending their side of the wall rather than taking it down.

It also helps to rotate people across boundaries. An engineer who has spent time in bring-up, writing firmware against real silicon, designs differently afterwards. A software engineer who has sat through a tape-out review understands why some hardware choices cannot be undone. These experiences build the shared understanding that no process document can.

Finally, leaders must hold the line on the shared milestones, even when it is tempting to declare one group done. A chip that taped out on time but cannot boot the SDK has not met the product milestone. Saying that clearly, without blame, keeps everyone pointed in the same direction.

## Takeaway

Hardware, firmware and system software are not three products. They are one product built by three crafts. When they share one schedule, one platform, one interface definition and one set of integrated milestones, problems surface early and are cheap to fix.

If your teams still pass work over a wall, start small. Pick one integrated milestone, build a shared prototype to reach it, and celebrate it together. The wall comes down one shared win at a time.
