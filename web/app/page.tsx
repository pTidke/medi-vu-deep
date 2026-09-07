import type { Metadata } from 'next';
import MapView from '@/components/map/MapView';

export const metadata: Metadata = {
  description:
    'Every California ZIP code area shaded by the chance it is among the worst '
    + 'served for healthcare, with the uncertainty shown. Search by town, county '
    + 'or ZIP; link to any area.',
  alternates: { canonical: '/' },
};

/* The map is the homepage. It is the strongest thing here, and putting a hero
   in front of it would cost the first impression for no gain. */
export default function Home() {
  return <MapView />;
}
