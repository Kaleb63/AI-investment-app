import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter } from 'react-router';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import App from './App';
import { SessionProvider } from './context/Session';
import { ErrorBoundary } from './components/common/UI';
import './styles/index.css';
import BootScreen from './components/BootScreen';

/**
 * By default, reuse fresh query results for two minutes and skip refetching
 * on window focus. Automatic retries are disabled for both reads and writes.
 */
const queryClient = new QueryClient({
  defaultOptions: {
    queries: { staleTime: 120000, retry: false, refetchOnWindowFocus: false },
    mutations: { retry: false },
  },
});
createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ErrorBoundary>
      <BootScreen />
      <BrowserRouter basename={import.meta.env.BASE_URL}>
        <QueryClientProvider client={queryClient}>
          <SessionProvider>
            <App />
          </SessionProvider>
        </QueryClientProvider>
      </BrowserRouter>
    </ErrorBoundary>
  </StrictMode>,
);
