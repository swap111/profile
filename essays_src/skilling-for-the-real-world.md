---
title: Skilling for the Real World
theme: mentoring
tag: Skilling
summary: Why graduates need production-grade skills in labs, debug, documentation and communication, and what good mentoring looks like in practice.
---

Every year, thousands of bright engineering graduates in India walk into their first job and discover that they have been trained for a different world.

They know the theory. They can derive equations, recite protocols and pass difficult examinations. Then they are handed a board that does not boot, a simulation that hangs, or a bug report from a customer written in three angry sentences. Nothing in the syllabus prepared them for that moment.

This gap has occupied me for most of my career. My first classroom was in Goa, teaching VLSI and embedded systems. Years later I was recognized by the President of India for a paper on re-engineering engineering education. Today I mentor engineers inside companies and work as the skilling and mentoring partner of Ketuna, which focuses on semiconductor, embedded, product and system skills. The conviction behind all of it is the same: we can do much better at preparing young engineers for real work.

## The gap is not intelligence

Let me be clear about one thing first. The problem is not that our graduates are not capable. They are. Many are extraordinarily so.

The problem is that their training rewards a narrow kind of performance: knowing the right answer to a well-posed question, under time pressure, on paper. Real engineering rarely offers a well-posed question. It offers a messy situation with incomplete information, conflicting constraints and a deadline. The skill it rewards is not recall but judgement.

Imagine two freshers on their first week in a chip company. One topped the university examinations. The other spent many evenings in a college lab, burning out components and slowly learning to read a datasheet. Within a month, the second is usually more useful, not because they are smarter, but because they have already practised the actual work.

Our task as mentors and educators is to give every graduate that second kind of preparation.

## Four production-grade skills

When I think about what "production-grade" means for a young engineer in semiconductors and embedded systems, four skills come up again and again.

**1. Lab skills.** Using real instruments: an oscilloscope, a logic analyser, a power supply with current limits set sensibly, a debugger connected to real hardware. Knowing how to probe safely, how to read a waveform and how to tell a measurement problem from a design problem. These skills come only from hours at the bench, and no simulation fully replaces them.

**2. Debug.** This is the single most underrated skill in engineering education. Debugging is the disciplined process of forming a hypothesis, designing the smallest experiment that tests it, and narrowing the search space. It requires patience, note-taking and the humility to accept that the bug is probably in your own code. Good debuggers are not lucky. They are methodical.

**3. Documentation.** Writing down what you did, why you did it and how someone else can reproduce it. A design without documentation is a design that only its author can maintain, which means it is not really finished. In a production environment, the specification, the test plan, the bring-up notes and the release notes are as much a part of the product as the silicon or the code.

**4. Soft skills.** Communication, collaboration and ownership. Explaining a problem clearly to someone senior. Raising a risk early instead of hoping it goes away. Accepting review comments without defensiveness. Asking for help after an honest attempt, not before and not far too late. These are the skills that decide whether a good engineer becomes a trusted one.

None of these four is exotic. Yet few curricula teach any of them deliberately, and fewer still assess them.

## By hand first, then with tools

There is a temptation today to believe that AI tools make the fundamentals optional. Why learn to write a testbench by hand if a tool can generate one? Why read a datasheet if you can ask a model to summarise it?

I see it differently. AI tools are powerful accelerators, and engineers should learn to use them well. But an accelerator multiplies what you already understand. If you do not know what a correct testbench looks like, you cannot tell when the generated one is quietly wrong. If you have never read a datasheet carefully, you will not notice when a summary drops the one footnote that matters.

So the principle I follow in mentoring is simple: by hand first, then with AI. Do the thing manually until you understand it, then use tools to do it faster. This is how our musical traditions have always taught. A tabla student does not begin with complex compositions. They spend months on basic strokes, slowly, until the hand knows them without thought. Only then does speed come, and with it, freedom. Engineering is no different.

## What good mentoring looks like

I have been mentored well and I have been mentored badly, and I have certainly made my own mistakes as a mentor. Over time, a few principles have become clear.

**Give real work, with a safety net.** Mentees learn most from real problems with real stakes. A good mentor hands over meaningful work, then stays close enough to catch serious mistakes before they become disasters.

**Ask before you tell.** When a mentee brings a problem, the first response should be a question. What have you tried? What do you think is happening? What would you check next? The answer you give them solves one problem. The question you ask them teaches them to solve the next one.

**Review the reasoning, not only the result.** A correct answer reached by luck is more dangerous than a wrong answer reached by sound reasoning. Look at how they got there.

**Make standards visible.** Show what a good bug report, a good design document or a good review comment looks like. Young engineers often fall short not because they do not care but because nobody showed them the bar.

**Celebrate the debug, not just the fix.** When someone tracks down a difficult problem methodically, say so in public. This tells the whole team what behaviour you value.

**Remember the guru–shishya spirit.** In our tradition, the relationship between teacher and student was never only about information. It was about character, discipline and care. A mentor who sees only the skill and not the person misses half the job.

Individual mentors matter, but the system matters more. A few changes would make a large difference.

Colleges can give students more hours in labs with real equipment, and assess debugging and documentation as seriously as theory. Companies can build structured onboarding with real projects and named mentors, rather than leaving freshers to read documents for weeks. Industry and academia can share problems, so that student projects look more like real products and less like exercises.

None of this requires enormous budgets. It requires attention and a willingness to treat skilling as a long-term investment rather than a cost.

## The takeaway

Our graduates are capable. What many lack is practice in the actual work: the bench, the debug session, the written record and the honest conversation.

Teach those deliberately. Learn by hand first, then with tools. Mentor with questions, standards and care. Do this well, and we will not just fill jobs; we will grow engineers who can build anything.
