# Medi-Vu pipeline.
#
# Targets run in dependency order. Everything writes to data/ (gitignored) and
# the website reads only the JSON and tiles produced by the last two steps.
#
# Requires:
#   MEDIVU_DATA      path to the downloaded source files (default ~/Downloads/datasets)
#   CENSUS_API_KEY   free key from api.census.gov/data/key_signup.html, or a .env file
#   tippecanoe       brew install tippecanoe

PY      ?= python
DATA    ?= $(HOME)/Downloads/datasets
GOLD     = data/gold
SILVER   = data/silver
TILES    = data/tiles
OSRM     = data/osrm

# Which travel cost the accessibility model decays over.
#   drivetime  OSRM road network, minutes   (default; needs the graph below)
#   haversine  straight line, kilometres    (the original model, kept runnable)
TRAVEL  ?= drivetime

# The Geofabrik California extract. Any dated filename works; the graph target
# normalises it to california.osm.pbf inside $(OSRM).
OSM_PBF ?= $(firstword $(wildcard $(DATA)/california-*.osm.pbf))
OSRM_IMAGE = ghcr.io/project-osrm/osrm-backend
OSRM_PORT ?= 5111
# osrm-routed refuses a table request whose sources+destinations exceed this,
# and the default of 100 is far too small for a 9,000-tract matrix.
OSRM_MAX_TABLE ?= 2000

export MEDIVU_DATA = $(DATA)

.PHONY: help all test mortality places barriers supply composite uncertainty \
        hotspots tiles web validate placenames clean deep-clean \
        osrm-graph osrm-serve osrm-stop drivetime

help:
	@echo "make all         run the whole pipeline end to end"
	@echo "make test        run the test suite (168 tests, no data needed)"
	@echo "make mortality   age-standardised mortality per ZCTA"
	@echo "make places      chronic disease prevalence per ZCTA"
	@echo "make barriers    uninsured and no-vehicle per ZCTA"
	@echo "make supply      E2SFCA accessibility over drive time"
	@echo "make osrm-graph  build the OSRM routing graph (once, ~20 min)"
	@echo "make osrm-serve  start the routing server"
	@echo "make drivetime   cache the tract-to-facility drive-time matrices"
	@echo "make composite   combine every layer into the index"
	@echo "make uncertainty Monte Carlo rank intervals"
	@echo "make hotspots    Getis-Ord Gi* spatial clustering test"
	@echo "make placenames  town and county names for every ZCTA"
	@echo "make validate    external validation against PLACES, SVI and HPSA"
	@echo "make tiles       vector tiles for the map"
	@echo "make web         JSON exports the website reads"
	@echo "make clean       remove generated data, keep downloads"
	@echo
	@echo "Targets depend on the code that builds them, so editing a pipeline"
	@echo "or a lib module rebuilds its output on the next run. Use -B to force."

all: composite uncertainty hotspots placenames validate tiles web

test:
	pytest -q

# ---- indicators ------------------------------------------------------------
# Each writes one gold table. They are independent of each other and can run
# in any order; the composite needs all of them.

mortality: $(GOLD)/zcta_mortality.parquet
$(GOLD)/zcta_mortality.parquet: pipelines/run_mortality.py lib/mortality.py lib/deaths.py
	$(PY) pipelines/run_mortality.py

places: $(GOLD)/zcta_places.parquet
$(GOLD)/zcta_places.parquet: pipelines/run_places.py pipelines/ingest/load_places.py
	$(PY) pipelines/run_places.py

barriers: $(GOLD)/zcta_barriers.parquet
$(GOLD)/zcta_barriers.parquet: pipelines/run_barriers.py pipelines/ingest/load_acs.py
	$(PY) pipelines/run_barriers.py

# Two steps: the extract scans NPPES once and caches provider counts by ZIP,
# so the accessibility model can be re-run with different catchment sizes
# without repeating an 11GB read.
$(SILVER)/supply_primary_care.parquet: pipelines/run_supply_extract.py pipelines/ingest/load_supply.py
	$(PY) pipelines/run_supply_extract.py

supply: $(GOLD)/zcta_supply.parquet
$(GOLD)/zcta_supply.parquet: $(SILVER)/supply_primary_care.parquet \
                             pipelines/run_supply.py lib/accessibility.py
	$(PY) pipelines/run_supply.py --travel $(TRAVEL)

# ---- drive time ------------------------------------------------------------
# Straight-line distance is the largest single source of rank uncertainty in the
# index and the only one resampling cannot address: thirty minutes is ~12km in
# city traffic and ~45km on a rural highway, so the error is systematic and runs
# in opposite directions for urban and rural areas. Routing removes it.
#
# Three steps, in order, and only the last one is cheap:
#   osrm-graph   build the road network once      (~20 min, a few GB)
#   osrm-serve   hold it in memory                (background)
#   drivetime    route the matrices and cache them

# Native binaries are preferred over the Docker image, and not for speed.
# osrm-extract on the California extract peaks around 8-10GB, and Docker
# Desktop ships an 8GB default that cannot be raised from a script — the build
# dies with exit 137 partway through partitioning, which reads like a crash
# rather than a memory limit. Native gets the whole host.
#   brew install osrm-backend   (macOS)
OSRM_NATIVE := $(shell command -v osrm-extract 2>/dev/null)
ifdef OSRM_NATIVE
  OSRM_RUN =
  OSRM_DIR = $(OSRM)
  CAR_LUA  = $(shell brew --prefix osrm-backend 2>/dev/null)/share/osrm/profiles/car.lua
else
  OSRM_RUN = docker run --rm -v "$(CURDIR)/$(OSRM):/data" $(OSRM_IMAGE)
  OSRM_DIR = /data
  CAR_LUA  = /opt/car.lua
endif

$(OSRM)/california.osrm.mldgr: $(OSM_PBF)
	@test -n "$(OSM_PBF)" || { echo "no california-*.osm.pbf in $(DATA)"; exit 1; }
	mkdir -p $(OSRM)
	cp $(OSM_PBF) $(OSRM)/california.osm.pbf
	$(OSRM_RUN) osrm-extract -p $(CAR_LUA) $(OSRM_DIR)/california.osm.pbf
	$(OSRM_RUN) osrm-partition $(OSRM_DIR)/california.osrm
	$(OSRM_RUN) osrm-customize $(OSRM_DIR)/california.osrm

osrm-graph: $(OSRM)/california.osrm.mldgr

# Port 5111, not 5000: macOS binds 5000 to the AirPlay Receiver, which answers
# 403 to everything and looks exactly like a misconfigured router.
osrm-serve: $(OSRM)/california.osrm.mldgr
ifdef OSRM_NATIVE
	@pkill -f "osrm-routed.*california" 2>/dev/null || true
	@# Output goes to a file, not the terminal: make waits on its shell's stdout,
	@# so a bare `&` starts the server and then hangs the target forever.
	nohup osrm-routed --algorithm mld --max-table-size $(OSRM_MAX_TABLE) \
		--port $(OSRM_PORT) $(OSRM)/california.osrm \
		> $(OSRM)/routed.log 2>&1 &
else
	docker rm -f medivu-osrm 2>/dev/null || true
	docker run -d --name medivu-osrm -p $(OSRM_PORT):5000 \
		-v "$(CURDIR)/$(OSRM):/data" $(OSRM_IMAGE) \
		osrm-routed --algorithm mld --max-table-size $(OSRM_MAX_TABLE) \
		/data/california.osrm
endif
	@echo "osrm-routed on :$(OSRM_PORT) (max-table-size $(OSRM_MAX_TABLE))"

osrm-stop:
	@pkill -f "osrm-routed.*california" 2>/dev/null || true
	@docker rm -f medivu-osrm 2>/dev/null || true

drivetime: $(SILVER)/drivetime_primary_care.npz
$(SILVER)/drivetime_primary_care.npz: $(SILVER)/supply_primary_care.parquet \
                                      pipelines/run_drivetime.py lib/routing.py
	$(PY) pipelines/run_drivetime.py

# ---- index -----------------------------------------------------------------

# Names are independent of every indicator: they depend only on geography, so
# they can be built at any point and nothing downstream blocks on them.
placenames: $(GOLD)/zcta_names.parquet
$(GOLD)/zcta_names.parquet: pipelines/run_placenames.py lib/placenames.py
	$(PY) pipelines/run_placenames.py

composite: $(GOLD)/zcta_composite.parquet
$(GOLD)/zcta_composite.parquet: $(GOLD)/zcta_mortality.parquet \
                                $(GOLD)/zcta_places.parquet \
                                $(GOLD)/zcta_barriers.parquet \
                                $(GOLD)/zcta_supply.parquet \
                                pipelines/run_composite.py lib/composite.py
	$(PY) pipelines/run_composite.py

uncertainty: $(GOLD)/zcta_composite_uncertainty_full.parquet
# TRAVEL is passed here too, not just to supply. A drive-time point estimate
# with a straight-line interval would describe two different models and neither
# output would say so.
$(GOLD)/zcta_composite_uncertainty_full.parquet: $(GOLD)/zcta_composite.parquet \
     pipelines/run_uncertainty_full.py lib/uncertainty.py
	$(PY) pipelines/run_uncertainty_full.py --travel $(TRAVEL)

hotspots: $(GOLD)/zcta_hotspots.parquet
$(GOLD)/zcta_hotspots.parquet: $(GOLD)/zcta_composite.parquet \
                               pipelines/run_hotspots.py lib/hotspots.py
	$(PY) pipelines/run_hotspots.py

# ---- validation ------------------------------------------------------------
# Prints to stdout. Nothing downstream depends on it, but the numbers it
# reports are what the methodology page quotes.

validate: $(GOLD)/zcta_composite.parquet
	$(PY) pipelines/validate_mortality_places.py
	$(PY) pipelines/validate_composite_svi.py
	$(PY) pipelines/validate_composite_hpsa.py

# ---- website artefacts -----------------------------------------------------

tiles: web/public/medivu.pmtiles
web/public/medivu.pmtiles: $(GOLD)/zcta_composite_uncertainty_full.parquet \
                           $(GOLD)/zcta_hotspots.parquet \
                           pipelines/run_tiles.py
	$(PY) pipelines/run_tiles.py
	tippecanoe -o $(TILES)/medivu.pmtiles -l zcta -Z4 -z12 --force \
		--detect-shared-borders --simplification=4 \
		--drop-densest-as-needed $(TILES)/zcta.geojson
	cp $(TILES)/medivu.pmtiles web/public/medivu.pmtiles

# One run writes every JSON the pages read AND the public CSV
# (web/public/data/medivu_zcta.csv). summary.json stands in for the set as
# the make target; listing both would run the exporter twice on make 3.81.
web: web/public/data/summary.json
web/public/data/summary.json: $(GOLD)/zcta_composite_uncertainty_full.parquet \
                              $(GOLD)/zcta_hotspots.parquet \
                              $(GOLD)/zcta_names.parquet \
                              pipelines/run_export_web.py
	$(PY) pipelines/run_export_web.py

# ---- housekeeping ----------------------------------------------------------

clean:
	rm -rf data/silver data/gold data/tiles data/_validation

deep-clean: clean
	rm -rf data/bronze
