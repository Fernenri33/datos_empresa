import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.app import app
from backend.data_store import DataStore
from tests.auth_support import authenticated_client


class PersistentChatTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = DataStore(Path(directory.name) / 'data.sqlite3')
        state_patch = patch.object(app.state, 'data_store', self.store)
        state_patch.start()
        self.addCleanup(state_patch.stop)

    def test_saved_dataset_can_be_listed_opened_and_deleted(self):
        client = authenticated_client(self)
        saved = client.post('/api/datasets', json={
            'filename': 'ventas.csv',
            'rows': [{'fecha': '2026-01-01', 'ventas': 250, 'costos': 100}],
        })
        self.assertEqual(saved.status_code, 200, saved.text)
        dataset_id = saved.json()['id']

        listing = client.get('/api/datasets')
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(listing.json()['datasets'][0]['filename'], 'ventas.csv')

        opened = client.get(f'/api/datasets/{dataset_id}')
        self.assertEqual(opened.status_code, 200)
        self.assertEqual(opened.json()['rows'][0]['ventas'], 250)

        deleted = client.delete(f'/api/datasets/{dataset_id}')
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(client.get('/api/datasets').json()['datasets'], [])
        self.assertEqual(client.get(f'/api/datasets/{dataset_id}').status_code, 404)

    def test_chat_uses_saved_rows_and_persists_messages(self):
        client = authenticated_client(self)
        saved = client.post('/api/datasets', json={
            'filename': 'ventas.csv',
            'rows': [{'fecha': '2026-01-01', 'ventas': 250, 'costos': 100}],
        })
        dataset_id = saved.json()['id']

        with patch('backend.app.AIService') as ai:
            ai.return_value.chat.return_value = 'Las ventas registradas suman 250.'
            response = client.post('/api/chat', json={
                'message': '¿Cuánto suman las ventas?',
                'dataset_ids': [dataset_id],
            })
            self.assertEqual(response.status_code, 200, response.text)
            supplied_datasets = ai.return_value.chat.call_args.args[0]
            self.assertEqual(supplied_datasets[0]['rows'][0]['ventas'], 250)

        messages = client.get('/api/chat/messages', params={'dataset_id': dataset_id})
        self.assertEqual(messages.status_code, 200)
        roles = [message['role'] for message in messages.json()['messages']]
        self.assertEqual(roles, ['user', 'assistant'])
        self.assertIn('250', messages.json()['messages'][1]['content'])

    def test_chat_rejects_unselected_or_missing_dataset(self):
        client = authenticated_client(self)
        response = client.post('/api/chat', json={'message': 'Resume los datos', 'dataset_ids': []})
        self.assertEqual(response.status_code, 400)
        response = client.post('/api/chat', json={'message': 'Resume', 'dataset_ids': ['missing']})
        self.assertEqual(response.status_code, 404)

    def test_conversation_history_keeps_unsaved_data_and_supports_resume_rename_delete(self):
        client = authenticated_client(self)
        created = client.post('/api/conversations', json={
            'message': 'Ventas del mes',
            'session_datasets': [{'filename': 'ventas.csv', 'rows': [{'ventas': 250}]}],
        })
        self.assertEqual(created.status_code, 200, created.text)
        conversation_id = created.json()['id']
        url = f'/api/conversations/{conversation_id}'
        with patch('backend.app.AIService') as ai:
            ai.return_value.chat.return_value = 'Total: 250.'
            for message in ['Total', 'Explica']:
                response = client.post('/api/chat', json={'message': message, 'conversation_id': conversation_id})
                self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(len(ai.return_value.chat.call_args.args[1]), 2)
        reopened = client.get(url).json()
        self.assertEqual(len(reopened['messages']), 4)
        self.assertEqual(reopened['datasets'][0]['rows'], [{'ventas': 250}])
        self.assertEqual(client.get('/api/datasets').json()['datasets'], [])
        self.assertEqual(client.patch(url, json={'title': 'Mi reporte'}).status_code, 200)
        self.assertEqual(client.get('/api/conversations').json()['conversations'][0]['title'], 'Mi reporte')
        other = self.store.create_conversation('other@example.com', 'Privado', [])
        for method in ['get', 'delete']:
            self.assertEqual(getattr(client, method)(f'/api/conversations/{other}').status_code, 404)
        self.assertEqual(client.patch(f'/api/conversations/{other}', json={'title': 'No'}).status_code, 404)
        self.assertEqual(client.post('/api/chat', json={'message': 'No', 'conversation_id': other}).status_code, 404)
        self.assertEqual(client.delete(url).status_code, 200)
        self.assertEqual(client.get(url).status_code, 404)
        self.assertEqual(client.get('/api/conversations').json()['conversations'], [])

    def test_legacy_messages_migrate_once_and_deleted_chats_stay_deleted(self):
        email = 'owner@example.com'
        dataset_id = self.store.save_dataset(email, 'ventas.csv', [{'ventas': 250}])
        self.store.add_message(email, dataset_id, 'user', 'Resumen')
        self.store.add_message(email, dataset_id, 'assistant', '250')
        with self.store.connect() as db:
            db.execute("DELETE FROM data_migrations WHERE name = 'conversation_history_v1'")
        reopened = DataStore(self.store.database)
        conversations = reopened.list_conversations(email)
        self.assertEqual(len(conversations), 1)
        conversation_id = conversations[0]['id']
        self.assertEqual(len(reopened.get_conversation(email, conversation_id)['messages']), 2)
        reopened.edit_conversation(email, conversation_id)
        self.assertEqual(DataStore(self.store.database).list_conversations(email), [])

    def test_chat_accepts_unsaved_files_without_persisting_them(self):
        client = authenticated_client(self)
        with patch('backend.app.AIService') as ai:
            ai.return_value.chat.return_value = 'Total: 250.'
            response = client.post('/api/chat', json={
                'message': 'Total',
                'session_datasets': [{'filename': 'ventas.csv', 'rows': [{'ventas': 250}]}],
                'history': [{'role': 'user', 'content': 'Hola'}],
            })
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(ai.return_value.chat.call_args.args[0][0]['rows'], [{'ventas': 250}])
            self.assertEqual(len(ai.return_value.chat.call_args.args[1]), 1)
        self.assertEqual(client.get('/api/datasets').json()['datasets'], [])
        self.assertEqual(client.get('/api/chat/messages').json()['messages'], [])

    def test_delete_all_removes_only_current_users_files_and_history(self):
        client = authenticated_client(self)
        saved = client.post('/api/datasets', json={'filename': 'a.csv', 'rows': [{'a': 1}]}).json()['id']
        self.store.add_message('api-test@example.com', saved, 'user', 'Hola')
        other = self.store.save_dataset('other@example.com', 'b.csv', [{'b': 2}])
        self.store.add_message('other@example.com', other, 'user', 'Conservar')
        response = client.delete('/api/datasets')
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['deleted'], 1)
        self.assertEqual(client.get('/api/datasets').json()['datasets'], [])
        self.assertEqual(self.store.list_messages('api-test@example.com', saved), [])
        self.assertEqual(len(self.store.list_datasets('other@example.com')), 1)
        self.assertEqual(len(self.store.list_messages('other@example.com', other)), 1)

    def test_repeated_saves_reuse_file_and_preserve_history(self):
        rows = [{'ventas': 250}]
        first = self.store.save_dataset('owner@example.com', 'ventas.csv', rows)
        self.store.add_message('owner@example.com', first, 'user', 'Resumen')
        repeated = self.store.save_dataset('owner@example.com', 'ventas.csv', rows)
        self.assertEqual(first, repeated)
        self.assertEqual(len(self.store.list_datasets('owner@example.com')), 1)
        self.assertEqual(len(self.store.list_messages('owner@example.com', repeated)), 1)
        self.store.save_dataset('owner@example.com', 'ventas.csv', [{'ventas': 300}])
        self.store.save_dataset('owner@example.com', 'otro.csv', rows)
        self.assertEqual(len(self.store.list_datasets('owner@example.com')), 3)
        self.assertNotEqual(first, self.store.save_dataset('other@example.com', 'ventas.csv', rows))

    def test_existing_duplicates_appear_once_without_deleting_history(self):
        first = self.store.save_dataset('owner@example.com', 'ventas.csv', [{'ventas': 250}])
        with self.store.connect() as db:
            db.execute(
                'INSERT INTO datasets SELECT ?, email, filename, content, created_at + 1 '
                'FROM datasets WHERE id = ?', ('legacy-copy', first),
            )
        self.store.add_message('owner@example.com', first, 'user', 'Historial anterior')
        listing = self.store.list_datasets('owner@example.com')
        self.assertEqual([row['id'] for row in listing], ['legacy-copy'])
        self.assertIsNotNone(self.store.get_dataset('owner@example.com', first))
        self.assertEqual(len(self.store.list_messages('owner@example.com', first)), 1)


if __name__ == '__main__':
    unittest.main()
