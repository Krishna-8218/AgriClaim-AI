import { useState } from 'react'
import { Route, BrowserRouter, Navigate, Routes } from 'react-router-dom'
import { AuthProvider } from './context/AuthContext'
import { LanguageProvider } from './context/LanguageContext'
import { ThemeProvider } from './context/ThemeContext'
import ProtectedRoute from './components/ProtectedRoute'
import LandingPage from './pages/LandingPage'
import AuthPage from './pages/AuthPage'
import FarmerDashboardPage from './pages/FarmerDashboardPage'
import NewAssessmentPage from './pages/NewAssessmentPage'
import AssessmentHistoryPage from './pages/AssessmentHistoryPage'
import AssessmentResultsPage from './pages/AssessmentResultsPage'
import PolicyAssistantPage from './pages/PolicyAssistantPage'
import ProfilePage from './pages/ProfilePage'

export default function App() {
  const [latestAssessment, setLatestAssessment] = useState(null)

  return (
    <ThemeProvider>
      <LanguageProvider>
        <AuthProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/" element={<LandingPage />} />
            <Route path="/login" element={<AuthPage defaultMode="login" />} />
            <Route path="/register" element={<AuthPage defaultMode="register" />} />
            <Route
              path="/dashboard"
              element={
                <ProtectedRoute>
                  <FarmerDashboardPage onSelectAssessment={setLatestAssessment} />
                </ProtectedRoute>
              }
            />
            <Route
              path="/assessment/new"
              element={
                <ProtectedRoute>
                  <NewAssessmentPage onAssessmentComplete={setLatestAssessment} />
                </ProtectedRoute>
              }
            />
            <Route
              path="/assessment/history"
              element={
                <ProtectedRoute>
                  <AssessmentHistoryPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/assessment/history/:assessmentId"
              element={
                <ProtectedRoute>
                  <AssessmentResultsPage latestAssessment={latestAssessment} />
                </ProtectedRoute>
              }
            />
            <Route
              path="/results"
              element={
                <ProtectedRoute>
                  <AssessmentResultsPage latestAssessment={latestAssessment} />
                </ProtectedRoute>
              }
            />
            <Route
              path="/policy-assistant"
              element={
                <ProtectedRoute>
                  <PolicyAssistantPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/profile"
              element={
                <ProtectedRoute>
                  <ProfilePage />
                </ProtectedRoute>
              }
            />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </BrowserRouter>
      </AuthProvider>
    </LanguageProvider>
  </ThemeProvider>
  )
}
