// React Hook to get a list of all languages available. English is hardcoded
import { useGetList } from 'react-admin'

const useGetLanguageChoices = () => {
  const { ids, data, loaded, loading } = useGetList(
    'translation',
    { page: 1, perPage: -1 },
    { field: '', order: '' },
    {},
  )

  const choices = [
    { id: 'en', name: 'English' },
    { id: 'zh-Hans', name: '简体中文' },
  ]
  if (loaded) {
    ids
      .filter((id) => !['en', 'zh-Hans'].includes(id))
      .forEach((id) => choices.push({ id, name: data[id].name }))
  }
  choices.sort((a, b) => a.name.localeCompare(b.name))

  return { choices, loaded, loading }
}

export default useGetLanguageChoices
