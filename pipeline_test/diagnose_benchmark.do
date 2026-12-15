* diagnose_benchmark.do
* Two checks on the Terra 2000 benchmark (dofiles#47).
* 1. Is old analyze_me_land_mod5 a clean subset of old analyze_me_flux, the
*    2021 full-grid Terra saved minutes after it? Then compares each T2000
*    variant and production with flux on the whole grid.
* 2. Where does old Terra have values that new Terra lacks, and the reverse,
*    by latitude band and in bright desert boxes, where the 3K Dark Target
*    product has no retrievals?
* Writes diagnose_benchmark_*.csv and a log to data_test.
* Run from dofiles/pipeline_test after T2000_test.do.

#delimit;
clear all;
set more off;

local year     2000;
local variants base C D;
local root     "S:/particulates/data_processing/data_test";
local oldflux  "S:/particulates/data_processing/data/dtas_backup_aug26/analyze_me_flux.dta";
local oldmod5  "S:/particulates/data_processing/data/dtas_backup_aug26/analyze_me_land_mod5.dta";
local prodfile "S:/particulates/data_processing/data/dtas/analyze_me.dta";

capture log close;
log using "`root'/diagnose_benchmark.log", replace text;

tempfile flux mod5 cells res;

* Old flux Terra 2000 on the full grid, with cell centres;
* ubergrid is 4320 x 1740 cells of 1/12 degree, row-major from the top left (85N, 180W);
use uber_code Terra`year' using "`oldflux'", clear;
rename Terra`year' old;
gen int row = ceil(uber_code / 4320);
gen int col = uber_code - (row - 1) * 4320;
gen double lat = 85 - (row - 0.5) / 12;
gen double lon = -180 + (col - 0.5) / 12;
save `flux';

***********************************************************;
* 1a. Old mod5 vs old flux on the same pixels;
***********************************************************;
use uber_code year Terra if year == `year' using "`oldmod5'", clear;
keep uber_code Terra;
merge 1:1 uber_code using `flux', keepusing(old);
display _n "=== 1a. Old mod5 Terra `year' vs old flux Terra`year' ===";
tab _merge;
keep if _merge == 3;
quietly count if !missing(Terra, old);
local nb = r(N);
quietly count if Terra == old & !missing(Terra, old);
local neq = r(N);
quietly count if missing(Terra) != missing(old);
local nmiss = r(N);
gen double absdiff = abs(Terra - old);
quietly summ absdiff;
display "mod5 pixels with both values: `nb'";
display "  identical: `neq' (" %5.1f 100 * `neq' / `nb' "%)";
display "  missing in one only: `nmiss'";
display "  max abs difference: " %9.6f r(max);
display "If identical is 100%, mod5 is a clean subset of flux and flux is the better benchmark.";

***********************************************************;
* 1b. Each variant and production vs old flux on the full grid;
***********************************************************;
tempname h;
postfile `h' str6 label double(n_grid n_old n_new n_both n_old_only n_new_only pearson spearman mean_new mean_old ratio share_within_001)
	using `res';

foreach v in `variants' prod {;
	if "`v'" == "prod" {;
		use uber_code Terra`year' using "`prodfile'", clear;
		rename Terra`year' new;
	};
	else {;
		local f "`root'/T`year'_`v'/MODIS_AOD/generated/yearly/ubergrid/dtas/Terra`year'avg.dta";
		capture confirm file "`f'";
		if _rc {;
			display "`v': no output, skipped";
			continue;
		};
		use v1 Terra`year'avg using "`f'", clear;
		gen long uber_code = v1;
		gen double new = Terra`year'avg / 1000 if Terra`year'avg != -9999;
	};
	keep uber_code new;
	merge 1:1 uber_code using `flux', keepusing(old) nogen;
	quietly count;
	local ng = r(N);
	quietly count if !missing(old);
	local no = r(N);
	quietly count if !missing(new);
	local nn = r(N);
	quietly count if !missing(new, old);
	local nb = r(N);
	quietly corr new old;
	local p = r(rho);
	quietly spearman new old;
	local sp = r(rho);
	quietly summ new if !missing(old);
	local mn = r(mean);
	quietly summ old if !missing(new);
	local mo = r(mean);
	quietly count if abs(new - old) < 0.001 & !missing(new, old);
	local sh = r(N) / `nb';
	post `h' ("`v'") (`ng') (`no') (`nn') (`nb') (`no' - `nb') (`nn' - `nb') (`p') (`sp') (`mn') (`mo') (`mn' / `mo') (`sh');
	save "`root'/diagnose_benchmark_`v'_vs_flux.dta", replace;
};
postclose `h';

display _n "=== 1b. Terra `year' vs old flux, full grid ===";
use `res', clear;
list, noobs;
export delimited using "`root'/diagnose_benchmark_vs_flux.csv", replace;

***********************************************************;
* 2. Coverage, old flux vs C and prod, by latitude band and desert box;
***********************************************************;
* Desert boxes are rough rectangles, lat and lon in degrees;
foreach v in C prod {;
	capture confirm file "`root'/diagnose_benchmark_`v'_vs_flux.dta";
	if _rc continue;
	use "`root'/diagnose_benchmark_`v'_vs_flux.dta", clear;
	merge 1:1 uber_code using `flux', keepusing(lat lon) nogen;
	gen str20 region = "";
	replace region = "Sahara"      if inrange(lat, 18, 30) & inrange(lon, -15, 30);
	replace region = "Arabia"      if inrange(lat, 16, 30) & inrange(lon, 40, 55);
	replace region = "Taklamakan"  if inrange(lat, 37, 41) & inrange(lon, 78, 88);
	replace region = "Atacama"     if inrange(lat, -27, -19) & inrange(lon, -71, -68);
	replace region = "Australia"   if inrange(lat, -30, -20) & inrange(lon, 120, 140);
	gen int band = 10 * floor(lat / 10);
	gen byte both     = !missing(new, old);
	gen byte old_only = !missing(old) & missing(new);
	gen byte new_only = missing(old) & !missing(new);
	gen double old_b = old if both;
	gen double new_b = new if both;

	display _n "=== 2. Coverage, old flux vs `v', by 10-degree latitude band ===";
	preserve;
	collapse (sum) both old_only new_only (mean) old_b new_b, by(band);
	list, noobs;
	export delimited using "`root'/diagnose_benchmark_coverage_lat_`v'.csv", replace;
	restore;

	display _n "=== 2. Coverage, old flux vs `v', bright desert boxes ===";
	keep if region != "";
	collapse (sum) both old_only new_only (mean) old_b new_b, by(region);
	list, noobs;
	export delimited using "`root'/diagnose_benchmark_coverage_desert_`v'.csv", replace;
};

log close;
