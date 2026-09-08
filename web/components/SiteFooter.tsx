import { SUMMARY, SOURCE_VINTAGES, REPO_URL, ISSUES_URL, CSV_PATH } from '@/lib/data';

/**
 * Provenance, licences and the way to reach the author. Rendered under every
 * document page; the map page prints the same lines in its rail. Every string
 * that could go stale — the build date, the source vintages — comes from
 * lib/data, so it is updated in one place or not at all.
 */
export default function SiteFooter() {
  return (
    <footer className="site-foot" aria-label="Provenance and licences">
      <p>
        {SUMMARY.generated && <>Data build {SUMMARY.generated}. </>}
        {SOURCE_VINTAGES}
      </p>
      <p className="foot-links">
        <a href={CSV_PATH}>Download the full table (CSV)</a>
        <a href={`${REPO_URL}/blob/main/LICENSE`}>Code MIT</a>
        <a href={`${REPO_URL}/blob/main/DATA_LICENSE`}>Data CC BY 4.0</a>
        <a href="https://www.openstreetmap.org/copyright">© OpenStreetMap contributors</a>
        <a href={REPO_URL}>Source</a>
        <a href={ISSUES_URL}>Report a correction</a>
      </p>
      <p>
        A research tool for finding places worth a closer look, not a clinical or
        policy instrument. No cookies, no analytics, no tracking.
      </p>
    </footer>
  );
}
