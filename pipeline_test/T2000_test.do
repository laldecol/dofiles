* T2000_test.do
* Test of the yearly Terra AOD step (dofiles#47). For each variant, runs
* daily2yearlyAOD -> raster2ubergrid -> raster2list in its own sandbox
* (run_stages.bat), then table2dta.do and compare_layer.do against the old
* (dtas_backup_aug26) and current Terra. Production data is not written.
* Run from dofiles/pipeline_test.
*
* Variants (daily2yearlyAOD_worker.py environment for the yearly mean):
*   base = current (should reproduce current production exactly)
*   A    = nocell (0.025 degree cell instead of the ubergrid cell)
*   B    = native (daily rasters' own sinusoidal grid and projection)
*   C    = native54008 (B, then labelled World Sinusoidal as the old code did)
*   D    = mosaic54008 (old method: mosaic MEAN, 16-bit integer, labelled 54008)
* A variant whose compare file already exists is not run again; delete its
* sandbox folder to rerun it.

#delimit;
clear all;
set more off;

local year     2000;
local variants base A B C D;
local envs     current nocell native native54008 mosaic54008;
local root     "S:/particulates/data_processing/data_test";
local oldfile  "S:/particulates/data_processing/data/dtas_backup_aug26/analyze_me.dta";
local prodfile "S:/particulates/data_processing/data/dtas/analyze_me.dta";

capture mkdir "`root'";
capture log close;
log using "`root'/T`year'_test.log", replace text;

local i = 0;
foreach v of local variants {;
	local ++i;
	local env : word `i' of `envs';
	local sb "`root'/T`year'_`v'";
	local inspect = cond("`v'" == "base", "--inspect", "");
	capture confirm file "`sb'/checks/compare_`v'.csv";
	if !_rc {;
		display _n "=== Variant `v': already done, skipped ===";
		continue;
	};

	display _n "=== Variant `v' (env `env') in `sb' ===";
	shell run_stages.bat --data-root "`sb'" --years `year' --env `env' `inspect';
	capture confirm file "`sb'/stages_ok.txt";
	if _rc {;
		display as error "run_stages failed for variant `v'; see `sb'/run_manifest.txt and `sb'/logs";
		exit 601;
	};

	do "../table2dta/table2dta.do" "`sb'/MODIS_AOD/generated/yearly/ubergrid/table" "Terra`year'avg.txt";
	do compare_layer.do "`sb'/MODIS_AOD/generated/yearly/ubergrid/dtas/Terra`year'avg.dta"
		Terra`year'avg Terra`year' 1000 "`sb'/checks" `v' "`oldfile'" "`prodfile'" aggregated_gpw_`year';
};

* One summary for all variants;
foreach kind in compare probes {;
	clear;
	tempfile all;
	save `all', emptyok;
	foreach v of local variants {;
		import delimited using "`root'/T`year'_`v'/checks/`kind'_`v'.csv", clear;
		append using `all';
		save `all', replace;
	};
	export delimited using "`root'/T`year'_`kind'.csv", replace;
};

use `all', clear;
list label name new old prod if inlist(name, "New York", "Delhi", "Sahara (Algeria)"), sepby(name) noobs;
import delimited using "`root'/T`year'_compare.csv", clear;
list label compare n_both n_x_only n_ref_only corr mean_diff ratio share_within_001
	if sample == "gpw", sepby(label) noobs;

log close;
