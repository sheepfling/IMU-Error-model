"""Optional offline acceptance check. Run after generating the full catalog with plots."""

import argparse
import json
from importlib import import_module
from io import StringIO
from pathlib import Path

from imu_error_model import catalog, load_profile_document_stream


def check(path: Path, channel: str | None) -> None:
    sync_playwright = import_module("playwright.sync_api").sync_playwright
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=channel)
        page = browser.new_page(offline=True, viewport={"width": 1360, "height": 940})
        page.set_default_timeout(5000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(path.resolve().as_uri())
        page.wait_for_selector("#query")
        devices = list(catalog.devices())
        hardware = [d for d in devices if d not in catalog.debug_devices()]
        links = page.locator(".list tbody a").evaluate_all("items => items.map(a => a.hash)")
        assert len(set(links)) == len(links) == len(hardware)
        assert page.locator(".hero .stats b").all_text_contents() == [
            str(len(hardware)),
            str(len({d.identity.family for d in hardware})),
            str(sum(len(d.profiles) for d in hardware)),
        ]
        assert page.evaluate("""() => [...document.querySelectorAll('.hero polyline')].every(line =>
            line.points[0].y < line.points[line.points.length-1].y)""")
        for term, expected in [
            ("Analog Devices", "ADIS16470"),
            ("adis1647x", "ADIS16475-3"),
            ("95520-10-625", "GS520"),
            ("cat_5630598", "Cat 563-0598"),
            ("Pulse-40 V1", "Pulse-40"),
            ("ADIS16470AMLZ", "ADIS16470"),
        ]:
            page.fill("#query", term)
            assert expected in page.locator(".list tbody a").all_text_contents()
        ####
        page.locator(".list tbody a").first.click()
        page.wait_for_selector("#model")
        page.go_back()
        page.wait_for_selector("#query")
        assert page.input_value("#query") == "ADIS16470AMLZ"
        page.go_forward()
        page.wait_for_selector("#model")
        initial = page.locator(".plot svg path[stroke-linecap]").first.get_attribute("d")
        page.locator("#model select").select_option("Band density")
        page.wait_for_url("**/band_density?model")
        assert initial != page.locator(".plot svg path[stroke-linecap]").first.get_attribute("d")
        assert "0.008" in page.locator("#model tbody").inner_text()
        with page.expect_download() as download:
            page.get_by_text("Export profile JSON").click()
        ####
        doc = load_profile_document_stream(StringIO(download.value.path().read_text()), fmt="json")
        assert doc.config == catalog["ADIS16470"].resolve("band_density").config
        chart = page.locator(".plot").first
        chart.locator(".menu summary").click()
        for kind in ["SVG", "PNG", "CSV", "Arrays"]:
            with page.expect_download() as download:
                chart.get_by_text(kind, exact=True).click()
            ####
            assert download.value.path().stat().st_size > 0
        ####
        axes = json.loads(download.value.path().read_text())
        assert axes["ylabel"] == "°/s"
        assert {line["channel"] for line in axes["lines"]} == {"Gyro X", "Gyro Y", "Gyro Z"}
        page.locator("nav").get_by_text("Compare").click()
        page.wait_for_selector(".pick")
        page.get_by_text("Add device").click()
        page.wait_for_selector(".pick:nth-of-type(3)")
        assert page.locator(".pick").count() == 3
        assert page.locator(".plot").first.locator("svg").count() == 1
        page.locator(".pick button").last.click()
        page.wait_for_function("document.querySelectorAll('.pick').length === 2")
        page.set_viewport_size({"width": 390, "height": 844})
        paths = [f"/device/{d.name}/{name}" for d in devices for name in d.profiles]
        result = page.evaluate(
            """async paths => {
          let charts=0;
          const archives=new Set(),local=new Set();
          for(const path of paths){
            await new Promise(done=>{
              window.addEventListener('hashchange',done,{once:true});
              location.hash=path;
            });
            if(!document.querySelector('#model') || document.documentElement.scrollWidth>390 ||
               /NaN|Infinity|undefined/.test(document.querySelector('main').innerHTML))throw Error(path);
            if(path.startsWith('/device/cat_')&&!document.querySelector('.warn')?.textContent.includes('proxy'))
              throw Error('Missing proxy warning '+path);
            charts+=document.querySelectorAll('.plot').length;
            for(const a of document.querySelectorAll('.refs a')){
              if(a.href.includes('github.com/sheepfling'))throw Error(a.href);
              if(a.textContent.startsWith('Archived PDF'))archives.add(a.href);
              if(a.textContent.startsWith('Local PDF'))local.add(a.getAttribute('href'));
            }
          }
          return {charts,archives:archives.size,local:[...local]};
        }""",
            paths,
        )
        assert result["charts"] == len(paths) * 8
        assert result["archives"] > 0
        for local in result["local"]:
            assert (path.parent / local).is_file()
        ####
        assert not errors, errors[:2]
        print(
            len(paths),
            "profiles,",
            result["charts"],
            "plots,",
            result["archives"],
            "PDF captures,",
            len(result["local"]),
            "local PDFs",
        )
        browser.close()
    ####
####


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path, nargs="?", default=Path("artifacts/catalog.html"))
    parser.add_argument("--channel", help="Installed Chromium channel, for example chrome")
    args = parser.parse_args()
    check(args.path, args.channel)
####
