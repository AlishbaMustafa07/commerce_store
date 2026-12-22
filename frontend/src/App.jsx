import { Route, Routes } from 'react-router-dom'
import Layout from './shared/components/Layout'
import { SCREENS } from './screens'

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        {SCREENS.map(({ path, Component }) => (
          <Route key={path} path={path} element={<Component />} />
        ))}
      </Route>
    </Routes>
  )
}
