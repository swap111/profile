---
title: A Chip Is Only Half a Product
theme: silicon
tag: Silicon · Systems
summary: Working silicon is a milestone, not a product. Boards, firmware, an SDK and production support are what turn a die into something customers can ship.
---

There is a moment every chip team knows. The first parts come back, the clocks lock, the processor fetches its first instruction, and somebody prints a line on a serial console. People clap. Somebody takes a photo of the screen.

It is a real achievement and it deserves the celebration. But I have learned to treat that moment as the halfway mark, not the finish line. A working die is a necessary condition for a product. It is nowhere near a sufficient one.

For more than two decades I have worked across chip design, architecture, embedded systems, product engineering and manufacturing. Today I lead chip and systems engineering at an AI processor company, which means my teams own the whole path: the chip, the boards it sits on, the software that makes it useful, and the production flow that makes it repeatable. That breadth has taught me one lesson above all others. Customers do not buy silicon. They buy a working system they can put into their own product, on their own schedule, with confidence.

## What the customer actually receives

Picture a product engineer at a company that wants to add on-device AI to a sensor. They have read your datasheet and they are interested. What do they need before they can commit?

They need an evaluation board that powers up the first time, with clear documentation of every jumper and connector. They need a reference design they can copy: schematic, layout guidelines, a bill of materials with parts they can actually buy. They need a toolchain that installs cleanly, example applications that build without edits, and a way to take a model they trained and run it on your chip. They need power numbers they can reproduce on their own bench. And before they place a volume order, they need to know your parts will arrive tested, qualified and on time.

Notice how little of that list is the chip itself. The silicon is the engine, but the customer experiences everything around it first. If the board is flaky or the SDK breaks on their machine, they will never get far enough to appreciate how good your architecture is.

## The four other halves

I like to describe a silicon product as five layers that must all be ready together.

**The chip.** Architecture, design, verification, physical implementation, and post-silicon validation. This is the layer most people picture when they hear "semiconductor company".

**The boards.** Evaluation boards, development kits, and reference designs. Board design for a low-power chip is its own craft: power sequencing, clean measurement points, sensible defaults for clocks and boot modes, and enough test access that a field engineer can debug a customer issue without a soldering iron.

**Firmware and system software.** Boot code, drivers, a hardware abstraction layer, power management, and the runtime that schedules work on the accelerator. For an AI processor this also includes the path from a trained model to something the hardware can execute: conversion, quantisation, compilation and profiling.

**The SDK and developer experience.** Installers, documentation, examples, release notes, and a support channel. This is where your chip meets the outside world. A clean SDK release is often the strongest sales tool a small chip company has.

**Production support.** Test programs for wafer sort and final test, characterisation data, qualification reports, packaging, traceability, and a supply plan. Without this layer you have a demo, not a product.

When one layer lags, the whole product waits for it. A beautiful chip with a six-month gap before the SDK is usable is, from the customer's point of view, a chip that ships six months late.

## Why chips end up as half products

I do not think teams leave out the other layers through carelessness. It usually happens for structural reasons.

The chip has the hardest deadline. Tape-out is expensive and visible, so it pulls every resource toward it. Board and software work gets scheduled "after silicon", which quietly means after the most important learning has already happened.

Skills are also siloed. Chip designers, board designers, firmware engineers and test engineers often report into different groups, use different tools and speak different vocabularies. Each group can be excellent on its own and still produce pieces that do not fit.

Finally, the chip is the part that feels like the "real" engineering. Documentation, installers and test programs look like support work. In my experience they are where products are won or lost.

## Building the whole product from day one

The practices that help are not exotic. They are mostly about starting the other layers early and keeping them honest.

**Define the product, not just the die.** The first specification should describe what the customer receives: the board, the software stack, the example applications and the production targets, alongside the chip features.

**Run software before silicon.** FPGA prototypes and simulation models let firmware and SDK teams write real code months before tape-out. When first silicon arrives, the boot code and drivers should already exist and have been exercised on something close to the real hardware.

**Design the board alongside the chip.** Pin-out, package, power rails and boot strapping are decisions that affect both. Board engineers in the chip reviews catch problems that are cheap to fix in RTL and expensive to fix on a PCB.

**Treat every SDK release as a product release.** Each release should ship with the boards it supports, tested on those boards, with release notes a customer can read. A release that only works in our lab is not a release.

**Bring test and production thinking into design.** Design-for-test, test time, and characterisation plans belong in the architecture discussion. A feature that cannot be tested economically in volume is a feature you will eventually disable.

**Give one person ownership of the whole.** Somebody must own the question "can a customer ship with this?", with authority across chip, board, software and production. Without that owner, each team optimises its own half.

## Takeaway

First silicon is worth celebrating. Just remember what it is: proof that one layer works. The product is the chip plus the boards, firmware, SDK and production support that let a customer build on it without needing you in the room.

If you lead a chip program, ask yourself a simple question at every milestone: if a customer received what we have today, could they ship? The honest answer tells you how much of the product you have really built.
