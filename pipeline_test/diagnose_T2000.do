* diagnose_T2000.do
* Follow-up checks on the T2000 test outputs (dofiles#47), using the dtas the
* test already wrote; nothing is rerun in ArcGIS.
*   1. Agreement with old Terra2000 on the regression sample (pixels in old
*      analyze_me_land_mod5.dta), Pearson and Spearman.
*   2. Shift test: correlation of new vs old with old moved by -3..3 rows and
*      columns. A peak away from (0,0) means the two grids are misaligned.
*   3. Pixels with old values but no new value, by latitude band.
* Writes diagnose_T2000_*.csv and a log to data_test. Run from dofiles/pipeline_test.

#delimit;
clear all;
set more off;

local year     2000;
local variants base A B C;
local root     "S:/particulates/data_processing/data_test";
local oldfile  "S:/particulates/data_processing/data/dtas_backup_aug26/analyze_me.dta";
local oldmod5  "S:/particulates/data_processing/data/dtas_backup_aug26/analyze_me_land_mod5.dta";
local ncols    4320;
local maxshift 3;

capture log close;
log using "`root'/diagnose_T`year'.log", replace text;

tempfile old sample res shifts;

use uber_code Terra`year' aggregated_gpw_`year' using "`oldfile'", clear;
rename (Terra`year' aggregated_gpw_`year') (old gpw_old);
save `old';

use uber_code year if year == `year' using "`oldmod5'", clear;
keep uber_code;
duplicates drop;
gen byte in_mod5 = 1;
save `sample';

tempname h s;
postfile `h' str6 label str8 sample double(n pearson spearman mean_new mean_old) using `res';
postfile `s' str6 label int(drow dcol) double(n pearson) using `shifts';

foreach v of local variants {;
	use v1 Terra`year'avg using "`root'/T`year'_`v'/MODIS_AOD/generated/yearly/ubergrid/dtas/Terra`year'avg.dta", clear;
	gen long uber_code = v1;
	gen double new = Terra`year'avg / 1000 if Terra`year'avg != -9999;
	keep uber_code new;
	merge 1:1 uber_code using `old', nogen;
	merge 1:1 uber_code using `sample', nogen keep(master match);
	replace in_mod5 = 0 if missing(in_mod5);

	* 1. Agreement by sample;
	foreach smp in gpw mod5 {;
		local cond = cond("`smp'" == "gpw", "gpw_old > 0 & !missing(gpw_old)", "in_mod5");
		quietly count if `cond' & !missing(new, old);
		local n = r(N);
		quietly corr new old if `cond';
		local p = r(rho);
		quietly spearman new old if `cond';
		local sp = r(rho);
		quietly summ new if `cond' & !missing(old);
		local mn = r(mean);
		quietly summ old if `cond' & !missing(new);
		local mo = r(mean);
		post `h' ("`v'") ("`smp'") (`n') (`p') (`sp') (`mn') (`mo');
		display "`v' | `smp': n `n', pearson " %6.4f `p' ", spearman " %6.4f `sp';
	};

	* 3. Old has a value, new does not, by 5-degree latitude band (GPW>0);
	gen int lat_band = 5 * floor((85 - (floor((uber_code - 1) / `ncols') + 0.5) / 12) / 5);
	gen byte old_only = !missing(old) & missing(new);
	gen byte new_only = missing(old) & !missing(new);
	preserve;
	keep if gpw_old > 0 & !missing(gpw_old);
	collapse (sum) old_only new_only (count) pixels = uber_code, by(lat_band);
	gen str6 label = "`v'";
	export delimited using "`root'/diagnose_T`year'_coverage_`v'.csv", replace;
	restore;

	* 2. Shift test on GPW>0 pixels: compare new at (r,c) with old at (r+dr, c+dc);
	keep uber_code new gpw_old;
	keep if gpw_old > 0 & !missing(gpw_old) & !missing(new);
	tempfile newv;
	save `newv';
	forvalues dr = -`maxshift'/`maxshift' {;
		forvalues dc = -`maxshift'/`maxshift' {;
			use `newv', clear;
			replace uber_code = uber_code + `dr' * `ncols' + `dc';
			merge 1:1 uber_code using `old', keep(match) nogen keepusing(old);
			quietly corr new old;
			post `s' ("`v'") (`dr') (`dc') (r(N)) (r(rho));
		};
	};
};
postclose `h';
postclose `s';

use `res', clear;
list, sepby(label) noobs;
export delimited using "`root'/diagnose_T`year'_samples.csv", replace;

use `shifts', clear;
export delimited using "`root'/diagnose_T`year'_shifts.csv", replace;
bysort label (pearson): gen byte best = _n == _N;
display _n "Best offset per variant (old moved by drow, dcol):";
list label drow dcol pearson if best, noobs;
list label drow dcol pearson if drow == 0 & dcol == 0, noobs;

log close;
