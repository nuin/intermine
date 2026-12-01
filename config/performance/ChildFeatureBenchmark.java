import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.Properties;
import java.util.Set;

import org.intermine.bio.postprocess.PopulateChildFeaturesProcess;
import org.intermine.metadata.ConstraintOp;
import org.intermine.objectstore.ObjectStoreWriter;
import org.intermine.objectstore.ObjectStoreWriterFactory;
import org.intermine.objectstore.query.BagConstraint;
import org.intermine.objectstore.query.ConstraintSet;
import org.intermine.objectstore.query.Query;
import org.intermine.objectstore.query.QueryClass;
import org.intermine.objectstore.query.QueryField;
import org.intermine.util.PropertiesUtil;

/** Runs only against the separate local YeastMine ingestion benchmark database. */
public class ChildFeatureBenchmark extends PopulateChildFeaturesProcess {
    private final Set<Integer> ids;

    private ChildFeatureBenchmark(ObjectStoreWriter writer, Set<Integer> ids) {
        super(writer);
        this.ids = ids;
    }

    @Override
    protected Query getAllParents() {
        Query query = super.getAllParents();
        if (ids != null) {
            ConstraintSet constraints = new ConstraintSet(ConstraintOp.AND);
            constraints.addConstraint(query.getConstraint());
            constraints.addConstraint(new BagConstraint(new QueryField(
                (QueryClass) query.getSelect().get(0), "id"), ConstraintOp.IN, ids));
            query.setConstraint(constraints);
        }
        return query;
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 1) {
            throw new IllegalArgumentException("Usage: ChildFeatureBenchmark <parent-ids.txt|all>");
        }
        Set<Integer> ids = null;
        if (!"all".equals(args[0])) {
            ids = new HashSet<>();
            for (String line : Files.readAllLines(Path.of(args[0]))) {
                ids.add(Integer.valueOf(line));
            }
        }
        Properties props = PropertiesUtil.getProperties();
        String database = "db.child-feature-benchmark";
        String source = database + ".datasource.";
        props.setProperty(source + "class", "com.zaxxer.hikari.HikariDataSource");
        props.setProperty(source + "dataSourceClassName", "org.postgresql.ds.PGSimpleDataSource");
        props.setProperty(source + "serverName", "127.0.0.1");
        props.setProperty(source + "port", "55496");
        props.setProperty(source + "databaseName", "yeastmine_child_bench");
        props.setProperty(source + "maxConnections", "5");
        props.setProperty(source + "user", props.getProperty("db.production.datasource.user"));
        props.setProperty(source + "password", props.getProperty("db.production.datasource.password"));
        props.setProperty(database + ".driver", "org.postgresql.Driver");
        props.setProperty(database + ".platform", "PostgreSQL");
        props.setProperty("os.child-feature-benchmark.class",
            "org.intermine.objectstore.intermine.ObjectStoreInterMineImpl");
        props.setProperty("os.child-feature-benchmark.db", database);
        props.setProperty("os.child-feature-benchmark.model", "genomic");
        props.setProperty("os.child-feature-benchmark.noNotXml", "true");
        props.setProperty("os.child-feature-benchmark.logTable", "executelog");
        props.setProperty("os.child-feature-benchmark.minBagTableSize", "1100");
        props.setProperty("osw.child-feature-benchmark.class",
            "org.intermine.objectstore.intermine.ObjectStoreWriterInterMineImpl");
        props.setProperty("osw.child-feature-benchmark.os", "os.child-feature-benchmark");
        ObjectStoreWriter writer = ObjectStoreWriterFactory.getObjectStoreWriter(
            "osw.child-feature-benchmark");
        try {
            long started = System.nanoTime();
            new ChildFeatureBenchmark(writer, ids).postProcess();
            System.out.println("PROCESS_MILLIS=" + ((System.nanoTime() - started) / 1000000));
        } finally {
            if (writer.isInTransaction()) {
                writer.abortTransaction();
            }
            writer.close();
        }
        System.exit(0);
    }
}
