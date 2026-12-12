import React, { Suspense, lazy } from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter, Route, Routes } from 'react-router-dom'
import { AuthProvider, useAuth } from './auth/AuthContext.jsx'
import HomePage from './pages/HomePage.jsx'
import './index.css'

// Each route downloads its own code only when it is opened.
const App = lazy(() => import('./App.jsx'))
const ResetPasswordPage = lazy(() => import('./pages/ResetPasswordPage.jsx'))
const ReviewPage = lazy(() => import('./pages/ReviewPage.jsx'))

function PageFallback() {
  return <div className="app-background grid min-h-screen place-items-center text-sm text-muted">Loading…</div>
}

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <BrowserRouter>
      <AuthProvider>
        <Suspense fallback={<PageFallback />}>
          <Routes>
            <Route element={<HomePageRoute />} path="/" />
            <Route element={<App />} path="/app/*" />
            <Route element={<ResetPasswordPage />} path="/reset-password" />
            <Route element={<ReviewPage />} path="/review/:token" />
            <Route element={<NotFoundPage />} path="*" />
          </Routes>
        </Suspense>
      </AuthProvider>
    </BrowserRouter>
  </React.StrictMode>,
)

function HomePageRoute() {
  const { session } = useAuth()
  return <HomePage session={session} />
}

function NotFoundPage() {
  return (
    <main className="app-background grid min-h-screen place-items-center px-5 py-12 text-center">
      <div className="max-w-lg">
        <p className="text-xs font-bold uppercase tracking-[0.17em] text-accent">404 · Page not found</p>
        <h1 className="mt-4 font-display text-4xl font-semibold tracking-tight text-copy">This page isn’t in the document.</h1>
        <p className="mt-3 text-sm leading-6 text-muted">The link may have moved. Return to Humanizer Pro and continue from there.</p>
        <a className="mt-7 inline-flex min-h-11 items-center justify-center rounded-control border border-accent/80 bg-accent px-5 text-sm font-semibold text-ink shadow-glow" href="/">Back to home</a>
      </div>
    </main>
  )
}
