---
title: Every Microwatt Is a Decision
theme: silicon
tag: Edge AI · Low Power
summary: Ultra-low-power AI at the edge is won through always-on domains, duty cycling and less data movement. Power is a product feature, not a late fix.
---

When people ask what is hard about building AI processors for the edge, they usually expect me to talk about compute: how many operations per second, which neural network layers we support, how big a model fits. Those questions matter. But on a battery-powered device that has to listen, watch or sense all day, the question that decides the product is much simpler. How long does the battery last?

I lead chip and systems engineering at an AI processor company that builds ultra-low-power processors, and I have come to believe one thing firmly. Power is not a number you measure at the end. It is the sum of hundreds of small decisions, made across the chip, the board and the software, by people who may never sit in the same meeting. Every microwatt is a decision someone made, or forgot to make.

## Average power is what the customer feels

Datasheets love peak numbers. Customers live with averages.

Think about a device that listens for a wake word. For most of its life nothing interesting is happening. Occasionally there is sound, and occasionally that sound needs a closer look. Rarely, it is the word that matters. The battery does not care how efficient your accelerator is during that rare burst. It cares about the weighted sum of every state the device spends time in.

A simple way to reason about this is a power budget table. List every operating state: deep sleep, always-on listening, feature extraction, inference, radio transmission. For each, write down the power and the fraction of time spent there. Multiply and add. In many always-on designs the result surprises people. The state that dominates is often not inference at all. It is the quiet listening state, or leakage in sleep, or a regulator that is efficient at high load and wasteful at low load.

Once you see the budget this way, priorities change. Saving a little in a state that runs ninety-something percent of the time beats saving a lot in a state that runs for a moment.

## The always-on domain is sacred ground

Most low-power SoCs split the chip into power domains. A small always-on domain stays alive, while larger domains for the main processor, the AI engine and the big memories are switched off when not needed.

That always-on domain deserves special treatment. Everything in it burns power all the time, so every gate there needs a reason to exist. Typical residents are a low-frequency clock, a wake-up controller, a small amount of retention memory, and just enough logic to watch a sensor and decide whether to wake the rest of the chip.

A few practices help keep it lean:

- **Push the first decision as close to the sensor as you can.** A simple energy or activity detector can reject most of the input before any large block wakes up.
- **Use buffers so the big domains can sleep longer.** A sensor FIFO lets data accumulate and be processed in one efficient burst, instead of waking the system for every sample.
- **Be strict about retention.** Retaining state is convenient but costs leakage. Decide deliberately what must survive sleep and what can be rebuilt cheaply on wake.
- **Watch the analog side.** Bias currents, reference circuits and the sensor interface can quietly outweigh the digital logic in the always-on budget.

## Duty cycling is a system design problem

The idea of duty cycling is easy: wake up, do the work quickly, go back to sleep. Doing it well is hard, because every wake-up has a fixed cost.

Power domains need time to ramp up and stabilise. Clocks need to start and lock. State must be restored, caches refilled, and the software stack must get back to where it was. If that overhead is large, waking often becomes expensive, and the "race to sleep" strategy loses its advantage.

This is where hardware and software must design together. The chip team decides how fast domains can switch and what state survives. The firmware team decides how work is batched and when the system decides it is safe to sleep. The board team chooses regulators and power-on sequencing. A decision in any one of them can undo the careful work of the others. I have seen enough designs to know that a single misconfigured peripheral clock, left running in sleep by default, can matter more than a clever circuit trick.

## Moving data costs more than computing on it

If there is one principle I would want every edge AI engineer to absorb, it is this. In modern chips, fetching data from memory, and especially from off-chip memory, usually costs far more energy than the arithmetic performed on it. Widely cited estimates from the research community put the gap at one to several orders of magnitude, depending on the memory and the process.

For neural network inference, which is mostly multiply and accumulate over large sets of weights and activations, this changes everything. The architecture questions that decide power are largely about data movement:

- Can the weights live in on-chip memory close to the compute, instead of being fetched repeatedly?
- Can the model be quantised to fewer bits, so each fetch moves less?
- Does the dataflow reuse each value many times once it has been loaded?
- Can we avoid writing intermediate results out and reading them back in?

This is why compute-near-memory and in-memory approaches attract so much interest for edge AI, and why the model, the compiler and the hardware must be designed with each other in mind. A model that looks small on paper can still be expensive if its structure forces data to bounce in and out of memory.

## Power as a product feature

When power is treated as a late measurement, it becomes a negotiation: the chip team blames the board, the board team blames the firmware, and the customer waits. When power is treated as a feature, it gets an owner, a budget and a test plan from the first day.

In practice that means a few things. Put power targets in the product requirements, by state, not just as one headline number. Build models early and update them as the design matures. Make sure boards have clean, separate measurement points for each rail so anyone can reproduce a number. Add power regression to the software release process, so a driver change that keeps a clock alive is caught before a customer finds it. And publish numbers the customer can measure on their own bench with their own workload.

## Takeaway

On the edge, the best AI processor is often not the fastest one. It is the one that does just enough work, at just the right moment, while moving as little data as possible, and then gets out of the way.

Treat every microwatt as a decision with an owner. Put the budget on the wall, measure it every release, and make sure hardware and software teams read the same table. The battery will tell you whether you got it right.
