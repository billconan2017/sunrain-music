import polyglotI18nProvider from 'ra-i18n-polyglot'
import deepmerge from 'deepmerge'
import dataProvider from '../dataProvider'
import config from '../config'
import en from './en.json'
import zh from './zh-Hans.json'
import { chinese, english } from './sunrain'

// Both primary locales must load synchronously, including on the login screen.
const bundled = { en, 'zh-Hans': zh }

function cachedTranslation(locale) {
  try {
    const current = JSON.parse(localStorage.getItem('translation'))
    if (current?.id === locale) return JSON.parse(current.data)
  } catch {
    // Ignore an incomplete cache and reload the selected language.
  }
}

function initialLanguage() {
  const requested = localStorage.getItem('locale') || config.defaultLanguage
  if (
    Object.prototype.hasOwnProperty.call(bundled, requested) ||
    cachedTranslation(requested)
  )
    return requested
  return 'zh-Hans'
}

export function retrieveTranslation(locale) {
  return dataProvider.getOne('translation', { id: locale }).then((res) => {
    localStorage.setItem('translation', JSON.stringify(res.data))
    return prepareLanguage(JSON.parse(res.data.data), locale)
  })
}

const removeEmpty = (obj) => {
  for (let k in obj) {
    if (
      Object.prototype.hasOwnProperty.call(obj, k) &&
      typeof obj[k] === 'object'
    ) {
      removeEmpty(obj[k])
    } else {
      if (!obj[k]) {
        delete obj[k]
      }
    }
  }
}

const prepareLanguage = (lang, locale) => {
  removeEmpty(lang)
  // Make "albumSong" and "playlistTrack" resource use the same translations as "song"
  lang.resources.albumSong = lang.resources.song
  lang.resources.playlistTrack = lang.resources.song
  // ra.boolean.null should always be empty
  lang.ra.boolean.null = ''
  // Fallback to english translations
  return {
    ...deepmerge(en, lang),
    sunrain: locale.startsWith('zh') ? chinese : english,
  }
}

const provider = polyglotI18nProvider((locale) => {
  const language = Object.prototype.hasOwnProperty.call(bundled, locale)
    ? bundled[locale]
    : cachedTranslation(locale)
  return language
    ? prepareLanguage(language, locale)
    : retrieveTranslation(locale)
}, initialLanguage())

export default {
  ...provider,
  async changeLocale(locale) {
    await provider.changeLocale(locale)
    localStorage.setItem('locale', locale)
    document.documentElement.lang = locale
  },
}
