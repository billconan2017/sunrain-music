import React from 'react'
import { Route } from 'react-router-dom'
import Personal from './personal/Personal'
import Studio from './studio/Studio'

const routes = [
  <Route exact path="/studio" component={Studio} key="studio" />,
  <Route exact path="/personal" render={() => <Personal />} key={'personal'} />,
]

export default routes
