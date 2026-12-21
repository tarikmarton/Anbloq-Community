from django.db import migrations, models


def restore_single_article_link(apps, schema_editor):
    database = schema_editor.connection.alias
    Topic = apps.get_model("knowledge", "KnowledgeTopic")
    Page = apps.get_model("knowledge", "Page")
    topics = Topic.objects.using(database)
    for topic in topics.select_related("group__forum").iterator():
        editions = Page.objects.using(database).filter(knowledge_topic_id=topic.pk).order_by("pk")
        # The oldest edition is the one previously attached to the topic.
        article_id = editions.values_list("pk", flat=True).first()
        if article_id:
            topics.filter(pk=topic.pk).update(article_id=article_id)


class Migration(migrations.Migration):
    dependencies = [("knowledge", "0008_publish_english_mathematics")]
    operations = [
        migrations.RunPython(migrations.RunPython.noop, restore_single_article_link),
        migrations.RemoveField(model_name="knowledgetopic", name="article"),
        migrations.AddConstraint(
            model_name="page",
            constraint=models.UniqueConstraint(
                fields=("knowledge_topic", "article_language"),
                condition=models.Q(knowledge_topic__isnull=False),
                name="knowledge_article_per_topic_language",
            ),
        ),
    ]
