import { SettingsView } from "./SettingsView";

// A page is required per locale segment; the interactive/translated content
// lives in a client component so it can read the i18n + app-state contexts.
export default function SettingsPage() {
  return <SettingsView />;
}
