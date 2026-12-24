// From inzoddwetrust/primer-panel@a8e18fe: frontend/src/router.ts (the form of an id)
// The addresses of the page. The container serves index.html for each of them
// (nginx/default.conf.template). Whether a person is in is no matter of the router:
// the door is shown at any address (HomePage.vue).
//
// The id of a party has its form: vue-router decodes a parameter, and one that is
// anything else would go into a path of the API. An address off the form, as any the
// page does not know, leads to the list.

import { createRouter, type Router, type RouterHistory } from 'vue-router'
import PartyList from './PartyList.vue'
import PartyNew from './PartyNew.vue'
import PartyPage from './PartyPage.vue'

const UUID = '[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}'

export function createPageRouter(history: RouterHistory): Router {
  return createRouter({
    history,
    sensitive: true, // an id is written in small letters, as the product writes it
    routes: [
      { path: '/', component: PartyList },
      { path: '/parties/new', component: PartyNew },
      { path: `/parties/:id(${UUID})`, component: PartyPage, props: true },
      { path: '/:rest(.*)*', redirect: '/' },
    ],
  })
}
