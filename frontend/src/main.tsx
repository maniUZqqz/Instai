/**
 * نقطهٔ ورودِ React: برنامه را داخلِ `BrowserRouter`، تأمین‌کنندهٔ زبان (`I18nProvider`) و بازخورد (`FeedbackProvider`) در `#root` سوار می‌کند و `styles.css` را وارد می‌کند.
 */
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import App from './App'
import { FeedbackProvider } from './components/feedback'
import { I18nProvider } from './i18n'
import './styles.css'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <I18nProvider>
      <FeedbackProvider>
        <BrowserRouter>
          <App />
        </BrowserRouter>
      </FeedbackProvider>
    </I18nProvider>
  </StrictMode>,
)
