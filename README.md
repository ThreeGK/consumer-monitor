# The Shopper Squeeze Index & The Trade Down Monitor

Two monthly readings of the U.S. consumer, built from public data. The Shopper Squeeze Index measures pressure on household budgets from essential costs, income and jobs, and savings and credit. The Trade Down Monitor measures whether spending on the same need is moving to the cheaper option faster than its 2011–2019 pace.

On both, 100 is the 2011–2019 normal and every 10 points is one standard deviation.

Live page: [data.thecornerofmainandmain.com](https://data.thecornerofmainandmain.com). Full methodology: [methodology.html](https://data.thecornerofmainandmain.com/methodology.html).

Most inputs come from FRED, which republishes BLS, BEA, Census Bureau and Federal Reserve series. Card delinquency comes from the New York Fed's Household Debt and Credit Report (history saved in `build/data/`), and consumer sentiment from the University of Michigan.

`build/refresh.py` builds both indexes from the monthly downloads and fills `build/public_template.html` to make `index.html` and the `share.png` image. `build/nyfed.py` adds each new New York Fed quarter. The page updates on the 28th of each month.

Gregg Katz · [The Corner of Main and Main](https://www.thecornerofmainandmain.com/)
