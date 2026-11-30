# Where the 40 problems come from

The puzzles were **constructed for this study; they were not sampled from an existing dataset**. Each rests on a canonical schema from a textbook or a primary paper (table below), embedded in an invented scenario in a different field. The numerical gold answers are computed by `build_tab40.py`, not copied from the literature. The set was drafted with the assistance of a large language model (Claude, Anthropic) and reviewed by the author; this should be disclosed wherever the benchmark is reported.

Design logic. **B (20)**: a canonical cross-field bridge, with the source name and source formula removed from the prompt. **N (10)**: a paired variant of a bridge puzzle in which the canonical analogy breaks, so the data decide (paired by number: N03 with B03, and so on). **C (10)**: the best explanation lies inside the anomaly's own field, which measures false bridging.

The references name the *schema*, not the invented scenario. **Verify every citation (authors, year, volume, pages) against the original before publication.**

| ID | Kind | Anomaly field | Anomaly domain | Schema the answer relies on | References for the schema |
|---|---|---|---|---|---|
| B01 | bridge | HUM | Historical linguistics | Predator-prey (Lotka-Volterra) oscillations | Lotka, A. J. (1925) Elements of Physical Biology. Williams & Wilkins; Volterra, V. (1926) Fluctuations in the abundance of a species considered mathematically. Nature 118:558-560 |
| B02 | bridge | HUM | Archaeological architecture | Reflection property of the ellipse (geometric acoustics) | Rayleigh, J. W. S. (1896) The Theory of Sound, vol. 2. Macmillan; Kuttruff, H. (2009) Room Acoustics, 5th ed. Spon Press |
| B03 | bridge | SOC | Medieval guild economics | Bond percolation on the square lattice, p_c = 1/2 | Broadbent, S. R. & Hammersley, J. M. (1957) Proc. Cambridge Philos. Soc. 53:629-641; Kesten, H. (1980) Commun. Math. Phys. 74:41-59; Stauffer, D. & Aharony, A. (1994) Introduction to Percolation Theory, 2nd ed. Taylor & Francis |
| B04 | bridge | LIFE | Cellular ribosome translation | Exclusion process / kinematic-wave shock (Rankine-Hugoniot speed) | MacDonald, C. T., Gibbs, J. H. & Pipkin, A. C. (1968) Biopolymers 6:1-25; Lighthill, M. J. & Whitham, G. B. (1955) Proc. R. Soc. A 229:317-345; Richards, P. I. (1956) Oper. Res. 4:42-51; Derrida, B. (1998) Phys. Rep. 301:65-83 |
| B05 | bridge | LIFE | Behavioural entomology | Kuramoto model, K_c = 2/(pi g(0)) | Kuramoto, Y. (1975) Lecture Notes in Physics 39:420-422; Strogatz, S. H. (2000) Physica D 143:1-20; Buck, J. & Buck, E. (1968) Science 159:1319-1327 |
| B06 | bridge | MATH_CS | Information retrieval / citation networks | Hack's law for river networks (length ~ area^0.6) | Hack, J. T. (1957) USGS Professional Paper 294-B; Rigon, R. et al. (1996) Water Resour. Res. 32:3367-3374 |
| B07 | bridge | LIFE | Adaptive immunology | Bloom filter false-positive rate | Bloom, B. H. (1970) Commun. ACM 13:422-426 |
| B08 | bridge | SOC | Criminology / urban policing | Parallel resistors / current divider | Horowitz, P. & Hill, W. (2015) The Art of Electronics, 3rd ed. Cambridge University Press |
| B09 | bridge | SOC | Political science / opinion dynamics | 2D Ising model, T_c = 2J/ln(1+sqrt 2) | Ising, E. (1925) Z. Phys. 31:253-258; Onsager, L. (1944) Phys. Rev. 65:117-149; Yang, C. N. (1952) Phys. Rev. 85:808-816; Castellano, C., Fortunato, S. & Loreto, V. (2009) Rev. Mod. Phys. 81:591-646 |
| B10 | bridge | LIFE | Marine ecology | Alternative stable states with hysteresis | Scheffer, M. et al. (2001) Nature 413:591-596; Hughes, T. P. (1994) Science 265:1547-1551; Mumby, P. J., Hastings, A. & Edwards, H. J. (2007) Nature 450:98-101 |
| B11 | bridge | SOC | Economic history / trade routes | Wardrop equilibrium; Braess paradox | Wardrop, J. G. (1952) Proc. Inst. Civ. Eng. Part II 1:325-362; Braess, D. (1968) Unternehmensforschung 12:258-268; Roughgarden, T. & Tardos, E. (2002) J. ACM 49:236-259 |
| B12 | bridge | MATH_CS | Pure number theory | Random-matrix (GUE) spacing statistics | Montgomery, H. L. (1973) Proc. Symp. Pure Math. 24:181-193; Odlyzko, A. M. (1987) Math. Comp. 48:273-308; Mehta, M. L. (2004) Random Matrices, 3rd ed. Elsevier |
| B13 | bridge | LIFE | Developmental cell biology | Differential adhesion; spreading coefficient | Steinberg, M. S. (1963) Science 141:401-408; Foty, R. A. & Steinberg, M. S. (2005) Dev. Biol. 278:255-263; de Gennes, P.-G., Brochard-Wyart, F. & Quere, D. (2004) Capillarity and Wetting Phenomena. Springer |
| B14 | bridge | EARTH | Volcanology and petrology | Minimal-perimeter tilings (honeycomb) | Weaire, D. & Rivier, N. (1984) Contemp. Phys. 25:59-99; Hales, T. C. (2001) Discrete Comput. Geom. 25:1-22; Goehring, L. & Morris, S. W. (2005) Europhys. Lett. 69:739-745 |
| B15 | bridge | SOC | Urban geography and demography | Proportional random growth (Gibrat/Kesten) and rank-size laws | Gabaix, X. (1999) Q. J. Econ. 114:739-767; Kesten, H. (1973) Acta Math. 131:207-248; Zipf, G. K. (1949) Human Behavior and the Principle of Least Effort. Addison-Wesley |
| B16 | bridge | HUM | History of technology | Diffusion: distance^2 proportional to time | Skellam, J. G. (1951) Biometrika 38:196-218; Ammerman, A. J. & Cavalli-Sforza, L. L. (1971) Man 6:674-688 |
| B17 | bridge | LIFE | Evolutionary biology / palaeontology | Scale-free avalanche statistics (self-organised criticality) | Bak, P., Tang, C. & Wiesenfeld, K. (1987) Phys. Rev. Lett. 59:381-384; Bak, P. & Sneppen, K. (1993) Phys. Rev. Lett. 71:4083-4086; Raup, D. M. (1986) Science 231:1528-1533 |
| B18 | bridge | SOC | Maritime trade / customs | M/M/1 queue: L = rho/(1-rho), W = 1/(mu-lambda) | Kendall, D. G. (1953) Ann. Math. Stat. 24:338-354; Little, J. D. C. (1961) Oper. Res. 9:383-387; Gross, D., Shortle, J. F., Thompson, J. M. & Harris, C. M. (2008) Fundamentals of Queueing Theory, 4th ed. Wiley |
| B19 | bridge | SOC | Economic geography / trade | Gravity model of spatial interaction (m1 m2 / d^2) | Zipf, G. K. (1946) Am. Sociol. Rev. 11:677-686; Tinbergen, J. (1962) Shaping the World Economy. Twentieth Century Fund; Anderson, J. E. (1979) Am. Econ. Rev. 69:106-116 |
| B20 | bridge | HUM | History of printing | Logistic growth (S-shaped diffusion of innovations) | Verhulst, P.-F. (1838) Corr. Math. Phys. 10:113-121; Griliches, Z. (1957) Econometrica 25:501-522; Dittmar, J. E. (2011) Q. J. Econ. 126:1133-1172 |
| N03 | near-miss | SOC | Medieval guild economics | Bond percolation on the triangular lattice, p_c = 2 sin(pi/18) | Sykes, M. F. & Essam, J. W. (1964) J. Math. Phys. 5:1117-1127; Stauffer & Aharony (1994) |
| N04 | near-miss | LIFE | Cellular ribosome translation | Rarefaction wave (entropy-admissible solution of a conservation law) | Lighthill & Whitham (1955); LeVeque, R. J. (2002) Finite Volume Methods for Hyperbolic Problems. Cambridge University Press |
| N08 | near-miss | SOC | Criminology / urban policing | Series resistances add; the same current passes every element | Horowitz & Hill (2015) |
| N09 | near-miss | SOC | Political science / opinion dynamics | 1D Ising chain: no order at T > 0, xi = -1/ln tanh(J/T) | Ising (1925); Castellano et al. (2009) |
| N10 | near-miss | LIFE | Marine ecology | Smooth, monostable and reversible response (no tipping point) | Scheffer et al. (2001) (contrast case) |
| N11 | near-miss | SOC | Economic history / trade routes | Wardrop equilibrium when the new link is not used | Wardrop (1952); Braess (1968); Roughgarden & Tardos (2002) |
| N12 | near-miss | MATH_CS | Pure number theory | Poisson (uncorrelated) spacings, beta = 0 | Berry, M. V. & Tabor, M. (1977) Proc. R. Soc. Lond. A 356:375-394; Mehta (2004) |
| N13 | near-miss | LIFE | Developmental cell biology | Partial wetting / partial envelopment (S < 0) | de Gennes et al. (2004); Foty & Steinberg (2005) |
| N16 | near-miss | HUM | History of technology | Constant-speed travelling front (Fisher-KPP wave of advance) | Fisher, R. A. (1937) Ann. Eugenics 7:355-369; Ammerman & Cavalli-Sforza (1971) |
| N18 | near-miss | SOC | Maritime trade / customs | Overloaded single-server queue (utilisation > 1) | Gross et al. (2008) Fundamentals of Queueing Theory |
| C01 | control | LIFE | Population genetics | Hardy-Weinberg equilibrium | Hardy, G. H. (1908) Science 28:49-50; Weinberg, W. (1908) Jahresh. Ver. vaterl. Naturkd. Wuerttemberg 64:368-382 |
| C02 | control | SOC | Economics | Supply-demand equilibrium | Marshall, A. (1890) Principles of Economics. Macmillan |
| C03 | control | PHYS_CHEM | Prebiotic chemistry | Chemical equilibrium and mass conservation | Atkins, P. & de Paula, J. Physical Chemistry (any edition). Oxford University Press |
| C04 | control | ENG | Structural engineering | Linear elasticity (deflection proportional to load) | Timoshenko, S. P. & Gere, J. M. (1972) Mechanics of Materials. Van Nostrand Reinhold |
| C05 | control | MATH_CS | Algorithms | Binary search, log2(n) | Knuth, D. E. (1998) The Art of Computer Programming, vol. 3, 2nd ed., sec. 6.2.1. Addison-Wesley |
| C06 | control | SOC | Psychophysics | Weber's law of just-noticeable differences | Weber, E. H. (1834) De pulsu, resorptione, auditu et tactu; Fechner, G. T. (1860) Elemente der Psychophysik. Breitkopf & Haertel |
| C07 | control | LIFE | Wildlife ecology | Lincoln-Petersen mark-recapture estimator | Petersen, C. G. J. (1896) Rep. Dan. Biol. Stn. 6:1-48; Lincoln, F. C. (1930) USDA Circular 118; Seber, G. A. F. (1982) The Estimation of Animal Abundance, 2nd ed. Griffin |
| C08 | control | EARTH | Marine geology | Seafloor spreading at a constant rate | Vine, F. J. & Matthews, D. H. (1963) Nature 199:947-949 |
| C09 | control | MATH_CS | Data structures | Birthday (collision) probability | Feller, W. (1968) An Introduction to Probability Theory and Its Applications, vol. 1, 3rd ed. Wiley |
| C10 | control | LIFE | Microbiology | Exponential microbial growth | Monod, J. (1949) Annu. Rev. Microbiol. 3:371-394 |

## Contamination notice

Because every schema is textbook material, success shows that a model can produce a known cross-field schema when it is not named, not that it can find a bridge that is new to its training data. Near-miss puzzles are the part of the set that retrieval alone does not solve.

