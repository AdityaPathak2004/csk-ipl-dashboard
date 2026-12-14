# Chennai's spin problem: what 51,901 balls say about CSK's next auction

*Three seasons of IPL data show where Chennai Super Kings keep losing ground, and the kind of players their auction team should be shopping for.*

**By Aditya Pathak, Nikhil Nagardona and Naga Rakesh Chowdary Nallamothu**

---

Chennai Super Kings are five-time IPL champions, for years the team everyone else measured themselves against. The last three seasons have been different. CSK won 7 of 14 completed matches in 2024, 4 of 14 in 2025 and 6 of 14 in 2026: 17 wins from 42 games.

Losing is easy to see. Knowing *where* in a match the losing happens is harder, and that is the question an auction team needs answered before it spends a single rupee. So we went through every ball CSK and the other nine franchises played across those three seasons, 51,901 of them, and compared Chennai with the rest of the league, over by over.

The answer is surprisingly specific.

## The runs go missing in the middle

A T20 innings has three phases: the powerplay (overs 1 to 6), the middle overs (7 to 15) and the death (16 to 20). CSK scored more slowly than the rest of the league in all three. Of the 20 overs in an innings, Chennai were behind in 16.

![CSK's batting run rate minus the league's in each over: behind in 16 of 20](../figures/fig0_over_by_over.png)

The biggest hole is in the middle. In overs 7 to 15, CSK scored 8.37 runs an over while the other nine teams scored 9.14. That gap of 0.77 an over sounds small. Across the nine middle overs it adds up to about seven runs an innings, the kind of margin that decides close games.

What makes this interesting is the other half of the picture. CSK's *bowling* was better than the league's in every phase, conceding 0.62 fewer runs an over in the middle overs. Chennai haven't been losing because of their bowlers. They've been losing because of their batting.

![Batting and bowling gaps by phase: every batting gap is negative, every bowling gap positive](../figures/fig1_phase_gaps.png)

## It's the spinners

When we split those middle overs by the type of bowler, the problem came into focus. Against fast and medium-pace bowling, CSK's batters scored 144 runs per 100 balls, close to the league's 150. Against spin they scored 124. The rest of the league scored 142.

That 18-run gap per 100 balls wasn't a one-season blip. It was 15.5 in 2024, 22.8 in 2025 and 15.6 in 2026.

It also isn't about getting out. CSK's batters lost a wicket against spin about as often as everyone else, once every 21 balls against the league's 23. They simply didn't hit the ball over the rope: 12% of their balls against spin went for four or six, against nearly 17% for other teams. Against spin, Chennai's middle order has been safe, and slow.

![Strike rate against pace and spin in overs 7 to 15, with the fastest spin-hitters from other teams](../figures/fig1b_middle_overs_spin.png)

Plenty of batters around the league do the opposite. Among players who faced at least 60 balls of middle-overs spin and got out less often than average, Rajat Patidar scored at 184, Cooper Connolly at 182 and Nicholas Pooran at 177. Whether any of them is available, or affordable, is a question for the auction room. The profile CSK need is not in doubt.

## No finisher in the top twelve

The last five overs tell a similar story. We ranked every batter with at least 60 balls at the death who got out less often than the league average. Marcus Stoinis led at 230.6 runs per 100 balls. The top ten all play for other teams. CSK's best, Sanju Samson, came 13th at 197.8; the league as a whole scored at 171.6.

![The fastest death-over finishers and where CSK's batters rank](../figures/fig2_death_finishers.png)

## The bowling is fine, but thin

With the new ball, Chennai are in good shape. Khaleel Ahmed ranked 8th of 41 powerplay bowlers when we combined runs conceded, dot balls and wickets, and the team gave away 0.34 fewer runs an over than the league in the first six overs.

![Powerplay bowlers by economy and dot-ball rate; CSK's bowlers in yellow](../figures/fig3_powerplay_bowlers.png)

The weakness is depth. In eight of nine season-and-phase combinations, CSK's top two bowlers took a bigger share of the team's wickets than other teams' top two did. In the 2025 powerplay, two bowlers took 85% of CSK's wickets; for the other teams the figure was 60%. In the 2026 death overs it was 75% against 49%. One injury and the wicket column empties.

![Share of wickets taken by each team's top two bowlers, CSK against the rest](../figures/fig4_wicket_dependence.png)

We also checked whether CSK won more often when particular key players played. For the 11 key players who missed at least five games, none showed a difference large enough to stand out from chance. No single star has been carrying the team.

## Home doesn't help

Chepauk has long been thought of as Chennai's fortress. In our data it is the slowest-scoring ground in the IPL: 8.80 runs an over, the lowest of the 12 grounds that hosted at least five matches. Spinners bowled 36% of the balls there.

That should suit a team built for those conditions. It hasn't. At Chepauk, CSK's batters outscored visiting batters against pace, 146 to 139 runs per 100 balls, but against spin they were slightly *slower* than the visitors, 129 to 131. CSK played 20 of their 42 games at home.

![Run rate by ground, and how CSK and visiting batters fared at Chepauk](../figures/fig5_chepauk.png)

## What CSK should do at the auction

Put together, the numbers point to three moves, in this order:

1. **Buy a middle-order batter who attacks spin.** It is the biggest and most consistent gap in CSK's game, and it matters twice, because nearly half of Chennai's matches are played at Chepauk, the slowest ground in the league and one of the most spin-heavy.
2. **Sign a proven finisher for the last five overs.** CSK's best ranked 13th of 40.
3. **Add a third wicket-taking bowler, and keep the new-ball attack.** The bowling is already better than the league's; it just relies on too few people.

Data can't tell a franchise who will be available, what they will cost or how they will fit in the dressing room. What it can do is make sure the money goes to the right problem. For Chennai, that problem is spin.

---

### How we did this

We used Cricsheet's ball-by-ball records for every IPL match in 2024, 2025 and 2026 (219 matches with full scorecards), with player profiles from CricketData.org. We organized the data into a SQLite database, answered each question with SQL, and then re-did every calculation independently in pandas; all 34 result tables matched. "The league" means every ball involving the other nine teams, added together. Rankings require at least 60 balls for batters and 120 for bowlers.

You can explore every chart, by season, in our interactive dashboard: https://adityapathak2004.github.io/csk-ipl-dashboard/

The code, data and full technical report are on GitHub: https://github.com/AdityaPathak2004/csk-ipl-dashboard

*This piece was written for EAS 503 at the University at Buffalo.*
