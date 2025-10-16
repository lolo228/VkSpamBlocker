"""
VK Spam Blocker - Консольная версия для EXE
"""

import vk_api
import time
import json
import logging
import os
import sys
from datetime import datetime

# Настройка логирования
def setup_logging():
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s',
        handlers=[
            logging.FileHandler('spam_blocker.log', encoding='utf-8'),
            logging.StreamHandler()
        ]
    )

class VKSpamBlocker:
    def __init__(self, token, config):
        """Инициализация бота для защиты от спама"""
        self.vk_session = vk_api.VkApi(token=token)
        self.vk = self.vk_session.get_api()
        self.config = config
        
        self.my_id = self.vk.users.get()[0]['id']
        self.last_message_id = 0
        self.processed_users = set()
        
        logging.info(f"Бот запущен для пользователя ID: {self.my_id}")
        
    def get_user_info(self, user_id):
        """Получение информации о пользователе"""
        try:
            user = self.vk.users.get(
                user_ids=user_id,
                fields='friends_count,followers_count,photo_id,verified,screen_name,has_photo'
            )[0]
            return user
        except Exception as e:
            logging.error(f"Ошибка при получении информации о пользователе {user_id}: {e}")
            return None
    
    def is_friend(self, user_id):
        """Проверка, является ли пользователь другом"""
        try:
            result = self.vk.friends.areFriends(user_ids=user_id)[0]
            return result['friend_status'] == 3
        except Exception as e:
            logging.error(f"Ошибка при проверке дружбы с {user_id}: {e}")
            return False
    
    def is_spam_account(self, user_id):
        """Анализ аккаунта на спам"""
        if self.is_friend(user_id):
            logging.info(f"Пользователь {user_id} - друг, пропускаем")
            return False
        
        user_info = self.get_user_info(user_id)
        if not user_info:
            return False
        
        spam_score = 0
        reasons = []
        
        # Критерий 1: Мало друзей
        friends_count = user_info.get('friends_count', 0)
        if friends_count < self.config['min_friends']:
            spam_score += 1
            reasons.append(f"Мало друзей ({friends_count})")
        
        # Критерий 2: Мало подписчиков
        followers_count = user_info.get('followers_count', 0)
        if followers_count < self.config['min_followers']:
            spam_score += 1
            reasons.append(f"Мало подписчиков ({followers_count})")
        
        # Критерий 3: Нет фотографии профиля
        has_photo = user_info.get('has_photo', 0)
        if has_photo == 0:
            spam_score += 1
            reasons.append("Нет фото профиля")
        
        # Критерий 4: Верифицированный аккаунт (НЕ спам)
        verified = user_info.get('verified', 0)
        if verified == 1:
            logging.info(f"Пользователь {user_id} верифицирован")
            return False
        
        # Критерий 5: Проверка имени на подозрительные паттерны
        first_name = user_info.get('first_name', '')
        last_name = user_info.get('last_name', '')
        full_name = f"{first_name} {last_name}".lower()
        
        for suspicious_word in self.config['suspicious_keywords']:
            if suspicious_word.lower() in full_name:
                spam_score += 2
                reasons.append(f"Подозрительное слово в имени: {suspicious_word}")
        
        # Критерий 6: Закрытый профиль с минимальной активностью
        is_closed = user_info.get('is_closed', False)
        if is_closed and friends_count < self.config['min_friends']:
            spam_score += 1
            reasons.append("Закрытый профиль с малой активностью")
        
        is_spam = spam_score >= self.config['spam_threshold']
        
        if is_spam:
            logging.warning(f"СПАМ обнаружен - ID: {user_id}, Имя: {first_name} {last_name}")
            logging.warning(f"Причины: {', '.join(reasons)}")
            logging.warning(f"Счет спама: {spam_score}/{self.config['spam_threshold']}")
        
        return is_spam
    
    def block_user(self, user_id):
        """Блокировка пользователя"""
        try:
            self.vk.account.ban(owner_id=user_id)
            logging.info(f"✓ Пользователь {user_id} заблокирован")
            return True
        except Exception as e:
            logging.error(f"Ошибка при блокировке пользователя {user_id}: {e}")
            return False
    
    def delete_conversation(self, user_id):
        """Удаление переписки с пользователем"""
        try:
            self.vk.messages.deleteConversation(user_id=user_id)
            logging.info(f"✓ Переписка с {user_id} удалена")
            return True
        except Exception as e:
            logging.error(f"Ошибка при удалении переписки с {user_id}: {e}")
            return False
    
    def process_user(self, user_id):
        """Обработка пользователя"""
        if user_id in self.processed_users:
            return
        
        logging.info(f"Получено сообщение от пользователя {user_id}")
        self.processed_users.add(user_id)
        
        if self.is_spam_account(user_id):
            if self.config['auto_block']:
                self.block_user(user_id)
                
                if self.config['delete_conversations']:
                    self.delete_conversation(user_id)
                
                self.save_blocked_user(user_id)
            else:
                logging.warning(f"Спам аккаунт {user_id} обнаружен, но автоблокировка отключена")
    
    def check_new_messages(self):
        """Проверка новых сообщений"""
        try:
            conversations = self.vk.messages.getConversations(count=20, filter='unread')
            
            if conversations['count'] > 0:
                for item in conversations['items']:
                    conversation = item['conversation']
                    last_message = item['last_message']
                    
                    if conversation['peer']['type'] == 'user':
                        user_id = conversation['peer']['id']
                        message_id = last_message['id']
                        
                        if last_message['from_id'] != self.my_id and message_id > self.last_message_id:
                            self.process_user(user_id)
                            
                            if message_id > self.last_message_id:
                                self.last_message_id = message_id
            
            return True
        except Exception as e:
            logging.error(f"Ошибка при проверке сообщений: {e}")
            return False
    
    def save_blocked_user(self, user_id):
        """Сохранение информации о заблокированном пользователе"""
        try:
            try:
                with open('blocked_users.json', 'r', encoding='utf-8') as f:
                    blocked = json.load(f)
            except FileNotFoundError:
                blocked = []
            
            blocked.append({
                'user_id': user_id,
                'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            })
            
            with open('blocked_users.json', 'w', encoding='utf-8') as f:
                json.dump(blocked, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logging.error(f"Ошибка при сохранении заблокированного пользователя: {e}")
    
    def run(self):
        """Запуск бота"""
        logging.info("="*60)
        logging.info("VK Spam Blocker запущен!")
        logging.info("Конфигурация:")
        logging.info(f"  - Минимум друзей: {self.config['min_friends']}")
        logging.info(f"  - Минимум подписчиков: {self.config['min_followers']}")
        logging.info(f"  - Порог спама: {self.config['spam_threshold']}")
        logging.info(f"  - Автоблокировка: {self.config['auto_block']}")
        logging.info(f"  - Интервал проверки: {self.config.get('check_interval', 10)} секунд")
        logging.info("="*60)
        
        check_interval = self.config.get('check_interval', 10)
        
        try:
            logging.info("Начинаю мониторинг сообщений...")
            while True:
                self.check_new_messages()
                time.sleep(check_interval)
        except KeyboardInterrupt:
            logging.info("\nБот остановлен пользователем")
        except Exception as e:
            logging.error(f"Критическая ошибка: {e}")
            raise


def get_token():
    """Получение токена из файла token.txt"""
    print("="*60)
    print("VK SPAM BLOCKER - Защита от спама в VK")
    print("="*60)
    print()
    
    # Определяем путь к папке с EXE
    if getattr(sys, 'frozen', False):
        # Если запущен как EXE
        application_path = os.path.dirname(sys.executable)
    else:
        # Если запущен как Python скрипт
        application_path = os.path.dirname(os.path.abspath(__file__))
    
    token_file = os.path.join(application_path, 'token.txt')
    
    # Проверяем наличие token.txt
    if not os.path.exists(token_file):
        print("❌ Файл token.txt не найден!")
        print()
        print(f"Создайте файл token.txt в папке:")
        print(f"   {application_path}")
        print()
        print("И поместите в него ваш VK Access Token")
        print()
        print("Как получить токен:")
        print("  1. Перейдите на https://vkhost.github.io/")
        print("  2. Выберите 'VK Admin'")
        print("  3. Войдите в VK")
        print("  4. Скопируйте токен")
        print("  5. Вставьте его в token.txt")
        print()
        input("Нажмите Enter для выхода...")
        sys.exit(1)
    
    # Читаем токен
    try:
        with open(token_file, 'r', encoding='utf-8') as f:
            token = f.read().strip()
    except Exception as e:
        print(f"❌ Ошибка чтения файла token.txt: {e}")
        input("Нажмите Enter для выхода...")
        sys.exit(1)
    
    if not token:
        print("❌ Файл token.txt пустой!")
        print()
        print("Поместите ваш VK Access Token в файл token.txt")
        print()
        input("Нажмите Enter для выхода...")
        sys.exit(1)
    
    print(f"✓ Токен загружен из: {token_file}")
    
    # Проверяем токен
    print("Проверка токена...")
    try:
        vk_session = vk_api.VkApi(token=token)
        vk = vk_session.get_api()
        user = vk.users.get()[0]
        
        print(f"✓ Токен валиден!")
        print(f"✓ Аккаунт: {user['first_name']} {user['last_name']} (ID: {user['id']})")
        print()
        
        return token
        
    except vk_api.exceptions.ApiError as e:
        print(f"\n❌ Ошибка API: {e}")
        print("Токен недействителен или истек!")
        print()
        print("Получите новый токен и обновите файл token.txt")
        print()
        input("Нажмите Enter для выхода...")
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ Ошибка: {e}")
        input("Нажмите Enter для выхода...")
        sys.exit(1)


def load_config():
    """Загрузка конфигурации"""
    default_config = {
        "min_friends": 10,
        "min_followers": 5,
        "spam_threshold": 3,
        "auto_block": True,
        "delete_conversations": True,
        "check_interval": 10,
        "suspicious_keywords": [
            "заработок", "бизнес", "работа", "доход",
            "casino", "казино", "ставки", "betting",
            "free", "бесплатно", "розыгрыш", "prize", "win", "выигрыш"
        ]
    }
    
    # Определяем путь к папке с EXE
    if getattr(sys, 'frozen', False):
        application_path = os.path.dirname(sys.executable)
    else:
        application_path = os.path.dirname(os.path.abspath(__file__))
    
    config_file = os.path.join(application_path, 'config.json')
    
    try:
        if os.path.exists(config_file):
            with open(config_file, 'r', encoding='utf-8') as f:
                config = json.load(f)
                print(f"✓ Конфигурация загружена из: {config_file}")
                return config
    except Exception as e:
        print(f"⚠ Ошибка загрузки config.json: {e}")
    
    print("⚠ Используется конфигурация по умолчанию")
    return default_config


def main():
    """Главная функция"""
    setup_logging()
    
    try:
        # Получаем токен
        token = get_token()
        
        # Загружаем конфигурацию
        config = load_config()
        
        print()
        if not config.get('auto_block', True):
            print("⚠️  РЕЖИМ ТЕСТИРОВАНИЯ - блокировка ОТКЛЮЧЕНА")
            print("   (auto_block = false в config.json)")
            print()
        print("Нажмите Enter для запуска или Ctrl+C для выхода...")
        input()
        print()
        
        # Создаем и запускаем бот
        bot = VKSpamBlocker(token, config)
        bot.run()
        
    except KeyboardInterrupt:
        print("\n\n👋 Программа завершена")
    except Exception as e:
        logging.error(f"Критическая ошибка: {e}")
        print(f"\n❌ Ошибка: {e}")
        input("\nНажмите Enter для выхода...")
        sys.exit(1)


if __name__ == "__main__":
    main()

