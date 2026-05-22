import { HomeView } from "./HomeView";

// A page is required per locale segment; the interactive/translated content
// lives in a client component so it can read the i18n context.
export default function LocaleHomePage() {
  return <HomeView />;
}
