---
title: Laya and Latency
theme: music
tag: Rhythm · Engineering
summary: What tabla and Mridangam taught a chip designer about clocks, timing margins and keeping a whole team on the same beat.
---

People sometimes ask how a tabla player ended up designing chips, or how a chip designer still finds time for the Mridangam. The honest answer is that I have never felt I was switching between two worlds. Both are about time. Both are about many parts agreeing on when something happens. And both punish you, quickly and publicly, when that agreement breaks.

In music we call it laya. In silicon we call it timing. This essay is about what the first has taught me about the second.

## Every circuit has a theka

A digital chip runs on a clock: a signal that rises and falls billions of times a second, and on each edge, millions of flip-flops capture new values at the same instant. Everything inside is arranged around that pulse. Data must leave one flip-flop, travel through a cloud of logic and arrive at the next one before the next edge comes. If it arrives too late, the chip computes the wrong answer.

Anyone who has accompanied a singer knows this world. The tabla's theka is the clock. In teentaal it is sixteen matras going round and round, steady, so that the singer, the harmonium and the sarangi can all place their phrases against it. The singer may do something very complex, but it is all measured against that pulse.

The first thing rhythm teaches you is respect for the clock. A clock is not exciting. Nobody in the audience praises the theka. But if it wavers, everything built on top of it wobbles, and the most beautiful taan in the world will sound wrong.

## Margin is the space to breathe

In chip design we talk about setup time and hold time. Data has to arrive a little before the clock edge, and stay stable a little after it. The difference between when the data actually arrives and when it absolutely must arrive is called slack. Positive slack means you are safe. Negative slack means the design fails.

A good musician lives with slack all the time without naming it. When you play a tihai that is meant to land on sam, you do not arrive at sam in a panic, with the last syllable squeezed in. You arrive with a little space. You were ready a fraction early, so the landing is relaxed and clean.

Beginners play with no margin. Every phrase is a scramble to fit. Experienced players seem unhurried even at fast tempo, because they have built margin into their hands. They are always slightly ahead of the beat in their mind, and exactly on it with their hands.

Teams are the same. A schedule with no slack is a schedule that fails at the first surprise. When I plan a programme, I look for the margin the way I would in a timing report: where is it thin, where is it negative, where are we pretending it exists when it does not.

## Skew, jitter and the drifting ensemble

Two other clock problems have close cousins on stage.

Clock skew is when the same clock edge reaches different parts of the chip at slightly different times. Each part thinks it is on time, but they disagree with each other. In an ensemble this happens when the tabla player and the singer each have their own private sense of the beat. Neither is wrong alone. Together they are out of step.

Jitter is when the clock edges themselves are uneven, a little early, a little late, without a pattern. In music this is the player who is "roughly" in time. Each stroke is close, but the listener feels a restlessness. Clean laya is not about being fast. It is about being even.

In an engineering organisation, skew looks like teams with different ideas of where the programme is. Design thinks we are at one milestone, software thinks we are at another, operations has a third view. Jitter looks like a team whose rhythm of meetings, reviews and decisions is irregular, so nobody can plan around it. The cure in both cases is the same as on stage: one shared, audible pulse that everyone can hear.

## Crossing between worlds

Big chips rarely have only one clock. Different blocks run at different speeds, and data must pass from one clock domain to another. This is one of the most delicate parts of design. If you pass a signal across without care, the receiving flip-flop can land in an uncertain state, neither zero nor one, for an unpredictable time. We call this metastability, and we guard against it with synchronisers and careful handshakes.

Indian music deals with crossings too. In a jugalbandi between Hindustani and Carnatic musicians, two traditions with different cycles, different syllables and different ways of keeping time must hand phrases back and forth. Having learned both tabla and Mridangam, I have felt how much care that takes. Before playing together, the musicians agree on the cycle, the tempo and the points where they will meet. The handshake is explicit, not assumed.

The same is true when one team hands work to another: architecture to design, design to verification, silicon to software, engineering to production. These are clock domain crossings of a human kind. Most programme failures I have seen happen not inside a team, but at the boundary between teams, where each side assumed the other was on the same beat.

## Being the clock for others

Here is the part of laya that I value most as a leader. The accompanist's job is not to shine. It is to make everyone else sound good. A great tabla player supports the singer so steadily that the singer feels free to take risks. They are the clock that lets everyone else improvise.

I think a head of engineering is the same. My job is often to be the steady theka: regular reviews that happen when they are meant to, decisions that come on time, a calm voice when a bring-up goes badly. If I keep the clock clean, the brilliant people around me can do their best and most daring work.

So my takeaway is this. Respect the clock, even when it is not glamorous. Build margin into your plans the way a musician builds it into the hands. Watch for skew and jitter in your team, not just in your silicon. Make every crossing between teams an explicit handshake. And if you lead, be the steady pulse that lets others take risks. That is laya, and it is also good engineering.
