/**
 * مسیریابیِ برنامه: همهٔ صفحه‌ها فرزندِ `Shell` هستند (پوسته با نوار و منو). صفحه‌های سنگین با `lazy` بار می‌شوند؛ مسیرهای «آزمایشگاه تولید» از `lab/routes.tsx` می‌آیند. مسیرِ تازه = یک `<Route>` اینجا + پیوند در `components/Shell.tsx`.
 */
import { lazy, Suspense } from 'react'
import { Route, Routes } from 'react-router-dom'
import { Shell } from './components/Shell'
import { Empty, LinkButton, Loading } from './components/ui'
import { useI18n } from './i18n'
import Dashboard from './pages/Dashboard'
import IdeasPage from './pages/Ideas'
import LibraryPage from './pages/Library'
import Models from './pages/Models'
import Monitor from './pages/Monitor'
import PagesList from './pages/PagesList'
import Settings from './pages/Settings'
import System from './pages/System'
import EpisodeEditor from './pages/EpisodeEditor'
import SeriesBuilder from './pages/SeriesBuilder'
import Wizard from './pages/Wizard'
import { CharactersTab } from './pages/workspace/CharactersTab'
import PublishingCentre, { PublishingTab } from './pages/workspace/Publishing'
import CoversPage from './covers/CoversPage'
import { ProfilesTab } from './pages/workspace/ProfilesTab'
import { IdentityTab } from './pages/workspace/IdentityTab'
import { EpisodesTab, HistoryTab, Overview, SeriesTab, Workspace } from './pages/workspace/Workspace'
import { labRoutes } from './lab/routes'
import ChoiceEditor, { ChoiceListTab } from './pipeline/Choice'
import QueuePage from './ops/Queue'
import ReportPage from './ops/Report'
import DownloadsPage from './ops/Downloads'
import WhatsNew from './ops/WhatsNew'

// the Remotion page carries the Remotion player: loaded only when the page is opened
const RemotionPage = lazy(() => import('./remotion/RemotionPage'))

/** صفحهٔ «پیدا نشد» برای مسیرِ ناشناخته. */
function NotFound() {
  const { t } = useI18n()
  return (
    <Empty
      icon="alert"
      title={t('notfound.title')}
      text={t('notfound.text')}
      action={
        <LinkButton to="/" variant="primary" icon="home">
          {t('nav.dashboard')}
        </LinkButton>
      }
    />
  )
}

/** ریشهٔ مسیریابی. */
export default function App() {
  return (
    <>
    <Routes>
      <Route element={<Shell />}>
        <Route index element={<Dashboard />} />
        <Route path="pages" element={<PagesList />} />
        <Route path="pages/new" element={<Wizard />} />
        <Route path="pages/:id" element={<Workspace />}>
          <Route index element={<Overview />} />
          <Route path="settings" element={<ProfilesTab />} />
          <Route path="identity" element={<IdentityTab />} />
          <Route path="characters" element={<CharactersTab />} />
          <Route path="series" element={<SeriesTab />} />
          <Route path="episodes" element={<EpisodesTab />} />
          <Route path="choice" element={<ChoiceListTab />} />
          <Route path="publishing" element={<PublishingTab />} />
          <Route path="history" element={<HistoryTab />} />
        </Route>
        <Route path="series/:id" element={<SeriesBuilder />} />
        <Route path="episodes/:id" element={<EpisodeEditor />} />
        <Route path="choice/:id" element={<ChoiceEditor />} />
        <Route path="publishing" element={<PublishingCentre />} />
        <Route path="covers" element={<CoversPage />} />
        <Route path="library" element={<LibraryPage />} />
        <Route path="ideas" element={<IdeasPage />} />
        <Route path="monitor" element={<Monitor />} />
        <Route path="settings" element={<Settings />} />
        <Route path="system" element={<System />} />
        <Route path="models" element={<Models />} />
        <Route path="queue" element={<QueuePage />} />
        <Route path="report" element={<ReportPage />} />
        <Route path="downloads" element={<DownloadsPage />} />
        <Route path="whats-new" element={<WhatsNew />} />
        <Route path="remotion" element={<Suspense fallback={<Loading />}><RemotionPage /></Suspense>} />
        {labRoutes}
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
    </>
  )
}
