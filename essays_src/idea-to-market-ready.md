---
title: From a Working Demo to a Market-Ready Product
theme: mentoring
tag: Advisory
summary: The gap between a deep-tech demo and a viable, scalable, market-ready product, and a practical checklist for founders who want to cross it.
---

Imagine a founder with a working demo and no product.

The demo is impressive. A board blinks to life, a model runs at the edge, a robot responds, numbers appear on a screen that nobody thought possible at that power or price. Investors lean forward. Friends say, "You have something here."

And they do. But what they have is a proof that the idea can work, once, on a bench, in the hands of the people who built it. What they need is something that works every time, in the hands of strangers, at a cost that leaves room for a business. The distance between those two things is where most deep-tech startups struggle.

I spend a good part of my advisory work in that gap, with deep-tech founders and as a strategic advisor to companies such as Yadot and Mobil-Flex. This essay describes how I think about it, and ends with the checklist I find myself returning to.

## Three words: viable, scalable, market-ready

When I describe what I help with, I use three words. Each means something specific.

**Viable** means the product can sustain a business. Somebody will pay for it, the price covers the cost with a margin, and the company can survive long enough to reach that point. A brilliant product with negative unit economics is not viable. It is a donation.

**Scalable** means the thing can be made, shipped and supported at volume without heroics. A demo built by the founding engineer at midnight is not scalable. A product that needs that engineer on every customer call is not scalable either.

**Market-ready** means it meets the real world's expectations: certifications, documentation, packaging, support, reliability, and a story that a buyer can repeat to their own boss.

A demo usually proves none of these. It proves feasibility. Feasibility is necessary, and it is wonderful, but it is the first step of several.

## Where demos and products differ

In the semiconductor and embedded world, the gap has a familiar shape. Here are the places it usually shows up.

**The happy path.** A demo works on the inputs its builders chose. A product must handle the inputs customers choose, including the strange, the malformed and the hostile. Most of the engineering effort in a real product goes into behaviour the demo never had to show.

**Hand-tuning.** Demos often run on settings that were tweaked by hand until things looked right. Products need those settings to be derived, documented and reproducible on every unit off the line.

**Variation.** One board works. Does the hundredth? Silicon varies across process corners, voltage and temperature. Components vary across suppliers and lots. A product must work across all of it, and that means characterization and margin, not luck.

**Software that someone else can use.** A demo's software is usually driven by its author. A product's software, the SDK, drivers, tools and examples, must be usable by an engineer at the customer's company who has never met you. If developers cannot adopt it, the best hardware in the world will sit on a shelf.

**Manufacturing and test.** How will each unit be tested before it ships? How long does that test take, and what does it cost? Who builds it, and what happens when yield drops? These questions are invisible in a demo and decisive in a product.

**Support and lifecycle.** Who answers when something fails in the field? How are updates delivered? How long will parts be available? Customers ask these questions early, especially in industrial and automotive markets.

None of this is glamorous. All of it decides whether the startup becomes a company.

## The founder's hardest shift

The engineering gap is real, but in my experience the harder gap is in the founder's mind.

A technical founder falls in love with the problem and the solution. That love is what carries them through the early years. But at some point the work changes from proving that something can be done to making sure that it is done reliably, cheaply and repeatedly, for people who do not care how clever it is.

This shift feels like a loss to many founders. The exciting part seems to be over. In fact, the most important part is beginning. A product is an act of service to a customer, and service is measured in reliability, not brilliance.

I often tell founders that the demo is a promise and the product is that promise kept. Investors fund the promise. Customers pay for the promise kept.

My role is not to run the company or design the product. It is to ask the questions that the founder is too close to ask, and to bring patterns from many years of taking chips and systems from specification to volume.

In practice, that means a few things. Reviewing the architecture with cost and manufacturability in mind, not only performance. Helping define what "done" means for a first customer release. Pointing out risks that are cheap to address now and expensive later. Helping prepare for customer and investor conversations, so the founder can explain not only what the technology does but why it will succeed as a business. And sometimes, simply being a calm voice when a schedule slips and everyone wants to panic.

Good advice is specific. "Focus on the customer" is a slogan. "Find three potential buyers this month and ask each what they would pay and what would stop them" is advice.

## A practical checklist

Here is the checklist I find myself using with deep-tech founders. It is not complete, and every product will add its own items, but it catches most of the common gaps.

**Customer and market**
- Can you name the first ten customers, not categories but actual organisations?
- Do you know what they use today and what it would cost them to switch?
- Is there a price at which they would buy, and does it leave you a margin?

**Product definition**
- Is there a written specification for the first release, with explicit non-goals?
- Do you know which features are essential and which can wait?
- Is "done" defined in terms the customer would recognise?

**Engineering robustness**
- Has the design been tested across voltage, temperature and process or component variation?
- Are all hand-tuned settings documented and reproducible?
- Is there a regression suite that runs automatically on every change?

**Software and adoption**
- Can an outside engineer get your SDK running from the documentation alone, in a day?
- Are there working examples for the three most common use cases?

**Manufacturing and cost**
- Do you know the unit cost at 1,000 and at 100,000 units?
- Is there a production test plan, with a target test time and coverage?
- Do you have a second source, or a plan for one, for critical parts?

**Compliance and support**
- Which certifications does your market require, and when will you start them?
- Who handles field failures, and how are updates delivered?

**Runway and milestones**
- What must the next round of funding see, and does your plan reach it with some margin?

If a founder can answer most of these clearly, the gap between demo and product is already narrowing.

## The takeaway

A demo proves the idea can work. A product proves it can work for others, every time, at a price that sustains a business.

Love the demo, then do the quieter work: harden it, document it, cost it, test it and support it. That is how an idea becomes something the market can actually use.
