---
title: When the Engineer Met the Balance Sheet
theme: mentoring
tag: Management
summary: What a rigorous 2.5-year management programme taught an engineer about markets, money and people, and why every builder should learn all three.
---

For a long time I believed that a good product sells itself.

Build the fastest chip, the cleanest firmware, the most elegant architecture, and the world will notice. It is a comforting belief for an engineer. It is also mostly wrong.

I studied at IIM Bangalore in the PGSEM, a rigorous two-and-a-half-year programme in Software Enterprise Management. I took it on while working as an engineer, which meant that every idea from the classroom met the reality of my own job within days. That collision was the real education. This essay is about what it taught me, and what I now pass on to engineers I mentor.

## Markets: the customer is not a specification

Engineers are trained to read specifications. A specification is precise, complete (we hope) and frozen (we wish). A market is none of these things.

The first shift the programme forced on me was to see the customer as a person with a problem, a budget and alternatives, rather than as a document. A customer does not want a processor with a certain number of operations per second. They want their device to last longer on a battery, cost less to build and reach the shelf before their competitor's. The specification is only our translation of that need, and translations can be wrong.

Once you see this, many engineering debates change shape. The question is no longer "Which design is technically better?" but "Which design solves the customer's problem at a price they will pay, in time for it to matter?" Sometimes the technically elegant option wins. Often it is the simpler, cheaper one that ships a quarter earlier.

I now ask the engineers I mentor a simple question about any feature they are excited about: who will pay for this, and what will they stop using when they do? If they cannot answer, the feature is a hobby, not a product. Hobbies are wonderful. They just belong on weekends.

## Money: cost, cash and time are design parameters

Before the programme, I knew in a vague way that companies care about money. Afterwards, I understood that money behaves like a physical quantity with its own laws, and that engineering decisions are full of financial decisions in disguise.

Consider three things every hardware engineer influences without always noticing:

- **Unit cost.** Every square millimetre of silicon, every extra board layer, every additional component adds cost to every unit you will ever ship. A small saving multiplied by volume becomes a business.
- **Cash flow.** A startup does not die because it is unprofitable on paper. It dies because it runs out of cash before revenue arrives. A slipped schedule is not just late; it is expensive in a way that can end the company.
- **Time value.** A product that arrives early earns more than the same product arriving late, because markets move and windows close.

Learning to read a balance sheet, a profit-and-loss statement and a cash-flow statement did not make me an accountant. It made me a better engineer. I started to treat cost, cash and time as design parameters, alongside power, performance and area. In semiconductor work we talk constantly about PPA trade-offs. I came to see that there is a fourth letter hidden in that acronym, and it is the one the board of directors reads first.

## People: organisations are systems too

The part of the programme that surprised me most was not finance or strategy. It was the study of people and organisations.

Engineers like systems. We like to think in blocks, interfaces and protocols. What I learned is that an organisation is also a system, with interfaces between teams, protocols for decisions and failure modes that look a lot like the bugs we chase in hardware. Deadlocks, where two teams each wait for the other. Starvation, where one group never gets the resources it needs. Lost messages, where a decision is made in one meeting and never reaches the people who must act on it.

Seeing an organisation this way made me less frustrated and more curious. When a project stalls, I no longer assume that someone is lazy or incompetent. I ask where the interface is broken. Who needs information they are not getting? Which incentives pull in opposite directions? Where is a decision waiting without an owner?

The programme also taught me something softer and more important: people do not follow plans, they follow people. A leader's credibility is built slowly through fairness, clarity and keeping small promises. No management framework replaces that.

## Two languages, one translator

Perhaps the most useful thing the programme gave me was bilingualism. I can now speak engineering and I can speak business, and I can translate between them.

This matters more than it sounds. In many companies, engineers and business leaders talk past each other. The engineer says, "We need two more months to close timing." The business leader hears, "Engineering is slow again." What the engineer means, and cannot express in business terms, is: "If we ship now, the part may fail in the field, and a recall will cost far more than two months." The business leader, meanwhile, is thinking about a customer commitment, a funding milestone and a team's salaries.

A translator in the room turns that standoff into a real decision. What is the risk, in money and reputation? What is the cost of delay? Is there a third option, such as shipping a limited version to a lead customer while the full part is finished? These are questions both sides can engage with, once someone puts them in a common language.

I encourage every senior engineer I mentor to become that translator. You do not need a management degree for it, though a good one helps. You need curiosity about how the business works and the humility to accept that the people on the other side of the table are also trying to do the right thing.

When a young engineer asks whether they should study management, my answer is not a simple yes or no. Instead, I suggest a few habits that capture most of the value:

- **Read your company's numbers.** If it publishes results, read them. If it is a startup, ask how long the runway is and what the next milestone must prove.
- **Price your decisions.** Before you argue for a design choice, estimate what it costs per unit and in schedule. You will be taken more seriously.
- **Meet a customer.** Even one conversation with a real user changes how you see your work.
- **Study the organisation like a block diagram.** Where are the interfaces? Where are decisions stuck?
- **Learn the other language.** Spend time with sales, finance and operations. Ask what keeps them awake.

## The takeaway

Engineering builds the product. Markets decide whether it matters, money decides whether it survives and people decide whether it gets built at all.

The PGSEM taught me to hold all four in one head. That, more than any single technique, is what I try to pass on: be excellent at your craft, and be curious about everything around it.
