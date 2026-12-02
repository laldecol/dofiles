* diagnose_mod5.do
* Compares Terra 2000 from each T2000 variant and from production with old
* analyze_me_land_mod5.dta, the target to replicate (dofiles#47). The old
* backup analyze_me.dta does not match old land_mod5 (corr .30), so it is not
* used here. Writes diagnose_mod5.csv and a log to data_test.
* Run from dofiles/pipeline_test after T2000_test.do.

#delimit;
clear all;
set more off;

local year     2000;
local variants base A B C D;
local root     "S:/particulates/data_processing/data_test";
local oldmod5  "S:/particulates/data_processing/data/dtas_backup_aug26/analyze_me_land_mod5.dta";
local prodfile "S:/particulates/data_processing/data/dtas/analyze_me.dta";

capture log close;
log using "`root'/diagnose_mod5.log", replace text;

tempfile ref res;
tempname h;
postfile `h' str6 label double(n_ref n_both n_ref_only pearson spearman mean_new mean_ref ratio share_within_001)
	using `res';

use uber_code year Terra if year == `year' using "`oldmod5'", clear;
keep uber_code Terra;
rename Terra ref;
save `ref';

foreach v in `variants' C_trunc C_round prod {;
	if "`v'" == "prod" {;
		use uber_code Terra`year' using "`prodfile'", clear;
		rename Terra`year' new;
	};
	else {;
		local dir = cond(inlist("`v'", "C_trunc", "C_round"), "C", "`v'");
		local f "`root'/T`year'_`dir'/MODIS_AOD/generated/yearly/ubergrid/dtas/Terra`year'avg.dta";
		capture confirm file "`f'";
		if _rc {;
			display "`v': no output, skipped";
			continue;
		};
		use v1 Terra`year'avg using "`f'", clear;
		gen long uber_code = v1;
		gen double new = Terra`year'avg / 1000 if Terra`year'avg != -9999;
		* C stored as 16-bit integers like the old yearly raster, truncated or rounded;
		if "`v'" == "C_trunc" replace new = int(Terra`year'avg) / 1000 if !missing(new);
		if "`v'" == "C_round" replace new = round(Terra`year'avg) / 1000 if !missing(new);
	};
	keep uber_code new;
	merge 1:1 uber_code using `ref', keep(using match) nogen;
	quietly count;
	local nr = r(N);
	quietly count if !missing(new, ref);
	local nb = r(N);
	quietly corr new ref;
	local p = r(rho);
	quietly spearman new ref;
	local sp = r(rho);
	quietly summ new if !missing(ref);
	local mn = r(mean);
	quietly summ ref if !missing(new);
	local mr = r(mean);
	quietly count if abs(new - ref) < 0.001 & !missing(new, ref);
	local sh = r(N) / `nb';
	post `h' ("`v'") (`nr') (`nb') (`nr' - `nb') (`p') (`sp') (`mn') (`mr') (`mn' / `mr') (`sh');
	display "`v' vs old mod5: matched `nb' of `nr', pearson " %6.4f `p' ", spearman " %6.4f `sp'
		", ratio " %6.4f `mn' / `mr';
};
postclose `h';

use `res', clear;
list, noobs;
export delimited using "`root'/diagnose_mod5.csv", replace;

log close;
