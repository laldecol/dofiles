* compare_layer.do
* Compares one new layer dta (output of table2dta.do) with the same variable in
* an old and a current analyze_me.dta, matched on uber_code. Writes
* compare_<label>.csv (coverage, correlation, differences) and
* probes_<label>.csv (values at the pixels in probes.csv) to outdir.
*
* do compare_layer.do newdta newvar refvar scale outdir label oldfile prodfile gpwvar
*   newdta:   layer dta from table2dta.do (v1 = uber_code)
*   newvar:   its value variable, e.g. Terra2000avg
*   refvar:   variable to compare with in analyze_me, e.g. Terra2000
*   scale:    divisor applied in mergedtas.do (1000 for Terra, 1 otherwise)
*   gpwvar:   population variable in oldfile used for the GPW>0 sample
*
* The variables new_trunc and new_round apply int() and round() before scaling,
* to mimic a raster stored as integers (the old 16_BIT_SIGNED AOD output).

#delimit;
args newdta newvar refvar scale outdir label oldfile prodfile gpwvar;
local here : pwd;
tempfile new old prod res;

* New layer, transformed as in mergedtas.do (-9999 to missing, then scale);
use "`newdta'", clear;
gen long uber_code = v1;
rename `newvar' raw;
replace raw = . if raw == -9999;
gen double new       = raw / `scale';
gen double new_trunc = int(raw) / `scale';
gen double new_round = round(raw) / `scale';
keep uber_code raw new new_trunc new_round;
save `new';

use uber_code `refvar' `gpwvar' using "`oldfile'", clear;
rename (`refvar' `gpwvar') (old gpw_old);
save `old';

use uber_code `refvar' using "`prodfile'", clear;
rename `refvar' prod;
save `prod';

* Comparison universe: pixels in the old file;
use `old', clear;
merge 1:1 uber_code using `new', keep(master match) gen(m_new);
merge 1:1 uber_code using `prod', keep(master match) gen(m_prod);
gen byte gpw_pos = gpw_old > 0 & !missing(gpw_old);

tempname h;
postfile `h' str12 label str20 compare str8 sample
	double(n_both n_x_only n_ref_only corr mean_x mean_ref mean_diff ratio
	p1_diff p50_diff p99_diff max_abs_diff share_within_001) using `res';

foreach pair in "new old" "new_trunc old" "new_round old" "new prod" {;
	local x : word 1 of `pair';
	local y : word 2 of `pair';
	foreach smp in all gpw {;
		local cond = cond("`smp'" == "all", "1", "gpw_pos");
		quietly count if `cond' & !missing(`x') & !missing(`y');
		local nb = r(N);
		quietly count if `cond' & !missing(`x') & missing(`y');
		local nx = r(N);
		quietly count if `cond' & missing(`x') & !missing(`y');
		local ny = r(N);
		foreach s in c mx my md rt p1 p50 p99 mad sh {;
			local `s' = .;
		};
		if `nb' > 0 {;
			capture drop d;
			gen double d = `x' - `y' if `cond' & !missing(`x') & !missing(`y');
			quietly corr `x' `y' if !missing(d);
			local c = r(rho);
			quietly summ `x' if !missing(d);
			local mx = r(mean);
			quietly summ `y' if !missing(d);
			local my = r(mean);
			quietly summ d, detail;
			local md = r(mean);
			local p1 = r(p1);
			local p50 = r(p50);
			local p99 = r(p99);
			local mad = max(abs(r(min)), abs(r(max)));
			local rt = `mx' / `my';
			quietly count if abs(d) < 0.001 & !missing(d);
			local sh = r(N) / `nb';
		};
		post `h' ("`label'") ("`x' vs `y'") ("`smp'") (`nb') (`nx') (`ny') (`c') (`mx') (`my')
			(`md') (`rt') (`p1') (`p50') (`p99') (`mad') (`sh');
		display "`label' | `x' vs `y' | `smp': matched `nb', `x' only `nx', `y' only `ny', corr " %6.4f `c'
			", mean diff " %8.5f `md' ", ratio " %6.4f `rt';
	};
};
postclose `h';

* Probe pixels;
preserve;
import delimited using "`here'/probes.csv", clear varnames(1);
keep name uber_code;
tempfile probes;
save `probes';
restore;
merge 1:1 uber_code using `probes', keep(match) nogen;
gen str12 label = "`label'";
order label name uber_code raw new old prod;
list name uber_code new old prod, noobs clean;
export delimited label name uber_code raw new new_trunc new_round old prod gpw_old
	using "`outdir'/probes_`label'.csv", replace;

use `res', clear;
export delimited using "`outdir'/compare_`label'.csv", replace;
