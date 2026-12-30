import React, { useState } from 'react'
import { useSelector } from 'react-redux'
import { Divider, ListItemIcon, makeStyles, MenuItem } from '@material-ui/core'
import clsx from 'clsx'
import {
  useTranslate,
  useLocale,
  MenuItemLink,
  getResources,
  usePermissions,
} from 'react-admin'
import ViewListIcon from '@material-ui/icons/ViewList'
import AlbumIcon from '@material-ui/icons/Album'
import LibraryMusicIcon from '@material-ui/icons/LibraryMusic'
import PersonAddIcon from '@material-ui/icons/PersonAdd'
import SubMenu from './SubMenu'
import { humanize, pluralize } from 'inflection'
import albumLists from '../album/albumLists'
import PlaylistsSubMenu from './PlaylistsSubMenu'
import LibrarySelector from '../common/LibrarySelector'
import config from '../config'

const useStyles = makeStyles(
  (theme) => ({
    root: {
      marginTop: theme.spacing(1),
      marginBottom: theme.spacing(1),
      transition: theme.transitions.create('width', {
        easing: theme.transitions.easing.sharp,
        duration: theme.transitions.duration.leavingScreen,
      }),
      paddingBottom: (props) => (props.addPadding ? '80px' : '20px'),
    },
    open: {
      width: 240,
    },
    closed: {
      width: 55,
    },
    active: {
      color: theme.palette.text.primary,
      fontWeight: 'bold',
    },
    accounts: {
      color: theme.palette.text.secondary,
      '& .MuiListItemIcon-root': { minWidth: theme.spacing(5) },
    },
  }),
  { name: 'SunrainMenu' },
)

const translatedResourceName = (resource, translate) =>
  translate(`resources.${resource.name}.name`, {
    smart_count: 2,
    _:
      resource.options && resource.options.label
        ? translate(resource.options.label, {
            smart_count: 2,
            _: resource.options.label,
          })
        : humanize(pluralize(resource.name)),
  })

const Menu = ({ dense = false }) => {
  const open = useSelector((state) => state.admin.ui.sidebarOpen)
  const translate = useTranslate()
  const requestsLabel = useLocale().startsWith('zh')
    ? '账号审核'
    : 'Account requests'
  const queue = useSelector((state) => state.player?.queue)
  const classes = useStyles({ addPadding: queue.length > 0 })
  const resources = useSelector(getResources)
  const { permissions } = usePermissions()

  // TODO State is not persisted in mobile when you close the sidebar menu. Move to redux?
  const [state, setState] = useState({
    menuAlbumList: true,
    menuPlaylists: true,
    menuSharedPlaylists: true,
  })

  const handleToggle = (menu) => {
    setState((state) => ({ ...state, [menu]: !state[menu] }))
  }

  const renderResourceMenuItemLink = (resource) => (
    <MenuItemLink
      key={resource.name}
      to={`/${resource.name}`}
      activeClassName={classes.active}
      primaryText={translatedResourceName(resource, translate)}
      leftIcon={resource.icon || <ViewListIcon />}
      sidebarIsOpen={open}
      dense={dense}
    />
  )

  const renderAlbumMenuItemLink = (type, al) => {
    const resource = resources.find((r) => r.name === 'album')
    if (!resource) {
      return null
    }

    const albumListAddress = `/album/${type}`

    const name = translate(`resources.album.lists.${type || 'default'}`, {
      _: translatedResourceName(resource, translate),
    })

    return (
      <MenuItemLink
        key={albumListAddress}
        to={albumListAddress}
        activeClassName={classes.active}
        primaryText={name}
        leftIcon={al.icon || <ViewListIcon />}
        sidebarIsOpen={open}
        dense={dense}
        exact
      />
    )
  }

  const subItems = (subMenu) => (resource) =>
    resource.hasList && resource.options && resource.options.subMenu === subMenu

  return (
    <div
      className={clsx(classes.root, {
        [classes.open]: open,
        [classes.closed]: !open,
      })}
    >
      {open && <LibrarySelector />}
      <SubMenu
        handleToggle={() => handleToggle('menuAlbumList')}
        isOpen={state.menuAlbumList}
        sidebarIsOpen={open}
        name="menu.albumList"
        icon={<AlbumIcon />}
        dense={dense}
      >
        {Object.keys(albumLists).map((type) =>
          renderAlbumMenuItemLink(type, albumLists[type]),
        )}
      </SubMenu>
      {resources.filter(subItems(undefined)).map(renderResourceMenuItemLink)}
      {permissions === 'admin' && (
        <MenuItemLink
          to="/studio"
          activeClassName={classes.active}
          primaryText={translate('sunrain.studio')}
          leftIcon={<LibraryMusicIcon />}
          sidebarIsOpen={open}
          dense={dense}
        />
      )}
      {permissions === 'admin' && (
        <MenuItem
          component="a"
          href="./accounts.html"
          target="_blank"
          rel="noopener noreferrer"
          title={requestsLabel}
          aria-label={requestsLabel}
          dense={dense}
          className={classes.accounts}
        >
          <ListItemIcon>
            <PersonAddIcon />
          </ListItemIcon>
          {open && requestsLabel}
        </MenuItem>
      )}
      {config.devSidebarPlaylists && open ? (
        <>
          <Divider />
          <PlaylistsSubMenu
            state={state}
            setState={setState}
            sidebarIsOpen={open}
            dense={dense}
          />
        </>
      ) : (
        resources.filter(subItems('playlist')).map(renderResourceMenuItemLink)
      )}
    </div>
  )
}

export default Menu
