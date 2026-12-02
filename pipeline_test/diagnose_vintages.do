* diagnose_vintages.do
* Reconciles the Terra comparisons (dofiles#47). compare_analyze_me.do found
* corr .886 between old and new land_mod5 (all mod5 years pooled), while the
* T2000 test finds about .30 for 2000 alone. Uses existing dtas only.
*   1. Old analyze_me Terra2000 vs old analyze_me_land_mod5 Terra (year 2000),
*      and the same for new: are the backup files internally consistent?
*   2. Old vs new Terra by year, on GPW>0 pixels: is 2000 the odd year out?
*   3. Old Terra2000 vs new Terra in other years: is old 2000 another year?
* Writes diagnose_vintages_*.csv and a log to data_test. Run from dofiles/pipeline_test.

#delimit;
clear all;
set more off;

local root    "S:/particulates/data_processing/data_test";
local olddir  "S:/particulates/data_processing/data/dtas_backup_aug26";
local newdir  "S:/particulates/data_processing/data/dtas";

capture log close;
log using "`root'/diagnose_vintages.log", replace text;

tempfile old new res;
tempname h;
postfile `h' str10 check str6 sample int(year_old year_new) double(n pearson spearman mean_old mean_new max_abs_diff)
	using `res';

* Terra variables in each wide file;
foreach vin in old new {;
	use "``vin'dir'/analyze_me.dta" in 1, clear;
	unab tv : Terra*;
	local `vin'_terra;
	foreach t of local tv {;
		if regexm("`t'", "^Terra([0-9][0-9][0-9][0-9])$") local `vin'_terra ``vin'_terra' `t';
	};
	display "`vin' analyze_me Terra variables: ``vin'_terra'";
	use uber_code ``vin'_terra' aggregated_gpw_2000 using "``vin'dir'/analyze_me.dta", clear;
	rename Terra* `vin'_Terra*;
	rename aggregated_gpw_2000 gpw_`vin';
	save ``vin'';
};

* 1. Wide file vs land_mod5, year 2000, within each vintage;
foreach vin in old new {;
	use uber_code year Terra if year == 2000 using "``vin'dir'/analyze_me_land_mod5.dta", clear;
	keep uber_code Terra;
	rename Terra mod5;
	merge 1:1 uber_code using ``vin'', keep(master match) keepusing(`vin'_Terra2000);
	quietly count if _merge == 1;
	display "`vin': land_mod5 pixels not in analyze_me: " r(N);
	quietly corr mod5 `vin'_Terra2000;
	local p = r(rho);
	local n = r(N);
	quietly summ mod5 if !missing(`vin'_Terra2000);
	local m1 = r(mean);
	quietly summ `vin'_Terra2000 if !missing(mod5);
	local m2 = r(mean);
	gen double d = abs(mod5 - `vin'_Terra2000);
	quietly summ d;
	post `h' ("wide_mod5") ("`vin'") (2000) (2000) (`n') (`p') (.) (`m1') (`m2') (r(max));
	display "`vin' wide Terra2000 vs land_mod5 Terra 2000: n `n', corr " %6.4f `p' ", max abs diff " r(max);
};

* 2 and 3. Old vs new by year, GPW>0 pixels (old GPW 2000);
use `old', clear;
merge 1:1 uber_code using `new', nogen;
keep if gpw_old > 0 & !missing(gpw_old);
foreach yo in 2000 2001 2005 2010 2015 {;
	capture confirm variable old_Terra`yo';
	if _rc continue;
	foreach yn of local new_terra {;
		local yn = substr("`yn'", 6, 4);

		* All years for 2000 (check 3), same year only for the others (check 2);
		if `yo' != 2000 & `yn' != `yo' continue;
		quietly count if !missing(old_Terra`yo', new_Terra`yn');
		if r(N) == 0 continue;
		local n = r(N);
		quietly corr old_Terra`yo' new_Terra`yn';
		local p = r(rho);
		quietly spearman old_Terra`yo' new_Terra`yn';
		local sp = r(rho);
		quietly summ old_Terra`yo' if !missing(new_Terra`yn');
		local m1 = r(mean);
		quietly summ new_Terra`yn' if !missing(old_Terra`yo');
		local m2 = r(mean);
		local chk = cond(`yo' == `yn', "same_year", "cross_year");
		post `h' ("`chk'") ("gpw") (`yo') (`yn') (`n') (`p') (`sp') (`m1') (`m2') (.);
		display "old `yo' vs new `yn': n `n', pearson " %6.4f `p' ", spearman " %6.4f `sp';
	};
};
postclose `h';

use `res', clear;
list, sepby(check) noobs;
export delimited using "`root'/diagnose_vintages.csv", replace;

log close;
