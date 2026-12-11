---
title: From Tape-Out to Production: The Quiet Journey
theme: silicon
tag: Silicon · Manufacturing
summary: After tape-out comes the less glamorous work that makes a chip a product: test, yield, characterisation, qualification and steady volume on the factory floor.
---

Tape-out gets the cake. The database goes to the foundry, the team gathers, someone gives a short speech, and there is a feeling that the hard part is done.

I understand the feeling, and I have shared it many times. But after more than two decades in this industry, including years close to high-volume manufacturing, I see tape-out differently now. It is the end of design and the start of a long, quiet journey that most people outside the industry never hear about. That journey decides whether the chip becomes a product customers can rely on, at a cost the business can live with.

## The path a wafer takes

Once the design is released, the foundry turns it into masks and starts processing wafers. Depending on the process and the number of layers, this takes from several weeks to a few months. Many teams ask the foundry to run some wafers at deliberately skewed process corners, sometimes called a corner or split lot, so they can see how the design behaves when transistors come out faster or slower than typical.

When wafers come out of the fab, each die is tested while still on the wafer. This step is called wafer sort or probe. A probe card touches the pads of each die, and a tester runs a test program that checks basic function, measures currents and screens out failing dies. The result is a wafer map: a picture of which dies passed and which failed, and why.

The good dies are then sent to an assembly and test partner, often called an OSAT. The wafer is thinned and diced, good dies are placed into packages, and the packaged parts go through final test on a tester and handler. Only parts that pass final test, are marked and packed, and pass outgoing inspection, reach a customer.

Every one of those steps needs engineering: test programs, probe cards, load boards, sockets, package design, and the data systems that tie them together.

## Test is a design problem

The most expensive lesson in manufacturing is learned when test is treated as an afterthought.

A chip that is hard to test is expensive to produce. Tester time is paid by the second, and at volume a few extra seconds per part matter. A chip that cannot be tested thoroughly lets defective parts escape to customers. Both problems are decided mostly during design, not on the test floor.

That is why design-for-test belongs in the architecture. Scan chains and compression for logic, built-in self-test for memories, repair capability for large memories, observable test modes for analog blocks, and access to internal clocks and voltages all make production test faster and more complete. Trim and fuse schemes let each part be calibrated, for example to centre a reference voltage or an oscillator frequency, and the unique identifier fused into each die lets you trace any part back to its wafer and position.

A useful practice is to plan the test flow during design reviews: what is tested at wafer sort, what at final test, what is covered by on-chip self-test, and roughly how long each step takes. If nobody can answer, the test cost of the product is still unknown.

## Yield and characterisation

Early yields are rarely what the business plan assumed. This is normal. Yield improvement is a discipline of its own, and it runs on data.

The usual starting point is a Pareto of failing bins: which tests fail most often? Then you look at wafer maps for patterns. Failures clustered at the wafer edge suggest a process issue. Failures that follow a regular pattern may point to the probe card or the test setup. Failures spread evenly and tied to one test may indicate a design margin problem or a test limit that is too tight.

Characterisation runs alongside this work. Parts from different process corners are tested across voltage and temperature to understand the real operating window. Shmoo plots show where each function passes and fails as two parameters change. The results tell you whether datasheet limits are achievable, how much guardband the production test needs, and whether test limits can be relaxed safely to recover yield or must be tightened to protect quality.

The goal is a test program that is both strict and fair: it rejects parts that would fail in the field and keeps parts that are good. Getting that balance right is how yield and quality improve together instead of trading against each other.

## Qualification: proving it will last

A part that works on the bench today must keep working for years in the customer's product. Qualification is how you show that, before volume shipments.

For most commercial and industrial chips, qualification follows industry standards, commonly JEDEC methods, and automotive parts follow the stricter AEC-Q100 flow. The typical tests include high-temperature operating life to accelerate wear-out, temperature cycling to stress the package and its connections, humidity and bias testing, moisture sensitivity preconditioning, and checks for electrostatic discharge and latch-up. Sample sizes, durations and pass criteria are defined by the standard and agreed with customers where needed.

Qualification takes time, often months, and it needs parts from production-representative material. That makes it a scheduling item that belongs in the plan from day one, not something to start once the first customer asks for a report.

## Life on the factory floor

Once a product is released to volume, the work shifts from discovery to control.

Every lot produces data. Yields, bin distributions, parametric trends and test times are watched for drift. Statistical limits flag outliers, so a part that technically passes but behaves very differently from its neighbours can be screened out. Returned parts from the field go through failure analysis, and the findings feed back into test programs and sometimes into the next design.

Cost reduction continues too: shorter test times, multi-site testing, better yields, cheaper packaging options where the reliability data supports them. Any change to the process, materials, sites or test flow is managed formally and communicated to customers through change notifications.

This is not glamorous work. It is steady, careful and data-driven. But it is where the business earns its margin and its reputation.

## Takeaway

The journey from tape-out to production is long, and most of it happens out of sight. Test, yield, characterisation, qualification and factory control are what turn a working design into a dependable product.

If you are designing a chip today, involve test and production engineers in your earliest reviews. Ask how each feature will be tested, how long it will take, and how you will know it will last. The answers will shape your design for the better, and your tape-out celebration will mark a beginning you are ready for.
